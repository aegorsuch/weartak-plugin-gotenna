import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import urllib.error
import urllib.parse
import urllib.request

spec = importlib.util.spec_from_file_location(
    "publisher", Path(__file__).resolve().parents[1] / "publish_github_release.py"
)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def environment():
    return {
        "CI_SERVER_HOST": "git.tak.gov", "CI_PROJECT_PATH": p.PROJECT,
        "CI_COMMIT_BRANCH": "main", "CI_DEFAULT_BRANCH": "main",
        "CI_COMMIT_REF_PROTECTED": "true", "CI_PIPELINE_SOURCE": "push",
        "GOTENNA_GITHUB_TOKEN": "fixture",
        "CI_PROJECT_ID": "6941", "CI_PIPELINE_ID": "123", "CI_PIPELINE_IID": "12",
        "CI_COMMIT_SHA": "a" * 40,
        "CI_PIPELINE_URL": f"https://git.tak.gov/{p.PROJECT}/-/pipelines/123",
    }


def asset(iid, asset_id=1):
    name = f"{p.ASSET_PREFIX}-5.9.0-p{iid}.apk"
    return {"id": asset_id, "name": name, "label": name, "state": "uploaded", "size": 3}


class API:
    def __init__(self, state=None):
        self.repo = {"full_name": p.REPO, "archived": False, "disabled": False}
        self.tag = True
        self.release = None
        if state:
            self.release = {
                "id": 1, "tag_name": p.TAG, "draft": False, "prerelease": False,
                "body": f"<!-- {p.MARKER} {json.dumps(state)} -->",
            }
        self.items, self.calls = [], []
        self.bad_download = False
        self.failure = None

    def request(self, method, path, data=None, **kwargs):
        self.calls.append((method, path))
        if self.failure and self.failure(method, path):
            raise p.PublishError("Injected API failure")
        if method == "GET" and path == "":
            return self.repo
        if path.startswith("git/ref/"):
            return {"ref": p.TAG} if self.tag else None
        if path.startswith("releases/tags/"):
            return copy.deepcopy(self.release)
        if method == "POST" and path == "releases":
            self.release = dict(data, id=1)
            return copy.deepcopy(self.release)
        if method == "POST" and "/assets?" in path:
            query = urllib.parse.parse_qs(path.partition("?")[2])
            name = query["name"][0]
            item = dict(asset(12, 100), name=name, label=query["label"][0])
            self.items.append(item)
            return item
        if method == "PATCH":
            self.release.update(data)
            return copy.deepcopy(self.release)
        if method == "GET" and path == "releases/1":
            return copy.deepcopy(self.release)
        if method == "DELETE":
            self.items = [a for a in self.items if a["id"] != int(path.rsplit("/", 1)[1])]
            return None
        raise AssertionError((method, path))

    def assets(self, release_id):
        return copy.deepcopy(self.items)

    def download_digest(self, asset_id):
        self.calls.append(("DOWNLOAD", str(asset_id)))
        return 3, "bad" if self.bad_download else hashlib.sha256(b"apk").hexdigest()


class PublisherTests(unittest.TestCase):
    def setUp(self):
        dispatch = patch.object(p, "dispatch_market_catalog")
        self.dispatch = dispatch.start()
        self.addCleanup(dispatch.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "verified-release"
        self.output.mkdir()
        self.apk = self.output / "weartak-plugin-gotenna-release.apk"
        self.apk.write_bytes(b"apk")
        self.digest = hashlib.sha256(b"apk").hexdigest()
        self.state = p.configuration(environment())
        (self.output / "SHA256SUMS").write_text(f"{self.digest}  {self.apk.name}\n")
        (self.output / "signer-sha256.txt").write_text(p.SIGNER)
        (self.output / "provenance.json").write_text(json.dumps(self.state))
        self.metadata = {
            "applicationId": "com.weartak.plugin.gotenna", "variantName": "release",
            "elements": [{
                "versionCode": 5900012, "versionName": "5.9.0-p12+aaaaaaaa",
                "outputFile": "goTenna-5.9.0-5900012-release.apk",
            }],
        }
        self.write_metadata()

    def write_metadata(self):
        (self.output / "output-metadata.json").write_text(json.dumps(self.metadata))

    def publish(self, api):
        p.publish(
            api, self.state, *p.artifact(self.root, self.state),
            asset_prefix=p.ASSET_PREFIX,
            catalog_token="dispatch-fixture",
        )

    def test_required_configuration(self):
        env = environment()
        for key in env:
            invalid = dict(env)
            del invalid[key]
            with self.subTest(key=key), self.assertRaises(p.PublishError):
                p.configuration(invalid)
        for key, value in (
            ("CI_COMMIT_REF_PROTECTED", "false"), ("CI_PIPELINE_SOURCE", "web"),
            ("CI_SERVER_HOST", "other"), ("CI_PROJECT_PATH", "company/gotenna"),
            ("CI_COMMIT_BRANCH", "feature"), ("CI_DEFAULT_BRANCH", "feature"),
            ("CI_PIPELINE_ID", "NaN"), ("CI_COMMIT_SHA", "short"),
            ("CI_PIPELINE_URL", "https://other.example"), ("CI_DEBUG_TRACE", "true"),
        ):
            with self.subTest(key=key), self.assertRaises(p.PublishError):
                p.configuration(dict(env, **{key: value}))

    def test_success_and_retry_are_idempotent(self):
        api = API()
        self.publish(api)
        self.assertFalse(api.release["draft"])
        self.assertFalse(api.release["prerelease"])
        self.assertEqual(api.release["make_latest"], "true")
        self.assertEqual(api.release["name"], f"{p.TITLE} (5.9.0-p12)")
        self.assertEqual(api.items[0]["name"], "WearTAK-Plugin-goTenna-5.9.0-p12.apk")
        self.assertEqual(api.items[0]["label"], api.items[0]["name"])
        self.assertIn(
            "https://github.com/aegorsuch/weartak-plugin-gotenna/releases/download/"
            "TAK.gov-Forge-CI-CD-Pipeline-Release/"
            "WearTAK-Plugin-goTenna-5.9.0-p12.apk",
            api.release["body"],
        )
        self.assertIn(self.state["source_sha"], api.release["body"])
        methods = [c[0] for c in api.calls]
        self.assertLess(methods.index("DOWNLOAD"), methods.index("PATCH"))
        self.publish(api)
        self.assertEqual(len(api.items), 1)
        self.assertEqual(self.dispatch.call_count, 2)
        self.dispatch.assert_called_with("dispatch-fixture")

    def test_cleanup_only_older_owned_after_confirmation(self):
        api = API(dict(self.state, pipeline_iid=11))
        api.items = [asset(11, 2), dict(asset(10, 3), label="human"), asset(13, 4)]
        self.dispatch.side_effect = lambda token: api.calls.append(("DISPATCH", "catalog"))
        self.publish(api)
        self.assertEqual({a["id"] for a in api.items}, {3, 4, 100})
        self.assertLess(api.calls.index(("GET", "releases/1")),
                        api.calls.index(("DELETE", "releases/assets/2")))
        self.assertLess(api.calls.index(("DELETE", "releases/assets/2")),
                        api.calls.index(("DISPATCH", "catalog")))

    def test_older_pipeline_does_not_write(self):
        api = API(dict(self.state, pipeline_iid=13))
        self.publish(api)
        self.assertTrue(all(c[0] == "GET" for c in api.calls))
        self.dispatch.assert_not_called()

    def test_unquoted_ownership_marker_is_migrated(self):
        api = API(self.state)
        api.release["body"] = (
            "<!-- gotenna-rolling-v1 {pipeline_id: 1823048, pipeline_iid: 28, "
            "pipeline_url: https://git.tak.gov/weartak-plugins/weartak-plugin-gotenna/"
            "-/pipelines/1823048, project_id: 6941, "
            "sha256: " + "a" * 64 + ", source_sha: " + "b" * 40 + "} -->"
        )
        self.state["pipeline_iid"] = 40
        (self.output / "provenance.json").write_text(json.dumps(self.state))
        self.metadata["elements"][0].update({
            "versionCode": 5900040, "versionName": "5.9.0-p40+aaaaaaaa",
            "outputFile": "goTenna-5.9.0-5900040-release.apk",
        })
        self.write_metadata()
        self.publish(api)
        self.assertEqual(p.release_state(api.release, "6941")["pipeline_iid"], 40)
        self.publish(api)
        self.assertEqual(len(api.items), 1)

    def test_unquoted_marker_rejects_malformed_or_newer_state(self):
        marker = (
            "{pipeline_id: 1823048, pipeline_iid: 28, "
            "pipeline_url: https://git.tak.gov/weartak-plugins/weartak-plugin-gotenna/"
            "-/pipelines/1823048, project_id: 6941, "
            "sha256: " + "a" * 64 + ", source_sha: " + "b" * 40 + "}"
        )
        for invalid in (
            marker.replace("/pipelines/1823048", "/pipelines/1"),
            marker.replace("project_id: 6941", "project_id: 1"),
            marker.replace("sha256: " + "a" * 64, "sha256: invalid"),
            marker + ", unexpected: true",
        ):
            api = API(self.state)
            api.release["body"] = f"<!-- {p.MARKER} {invalid} -->"
            with self.subTest(marker=invalid), self.assertRaises(p.PublishError):
                self.publish(api)
            self.assertTrue(all(method == "GET" for method, _ in api.calls))
        api = API(self.state)
        api.release["body"] = f"<!-- {p.MARKER} {marker} -->"
        self.publish(api)
        self.assertTrue(all(method == "GET" for method, _ in api.calls))
        self.dispatch.assert_not_called()

    def test_unquoted_marker_conflicting_retry_never_writes(self):
        marker = (
            "{pipeline_id: 123, pipeline_iid: 12, "
            "pipeline_url: https://git.tak.gov/weartak-plugins/weartak-plugin-gotenna/"
            "-/pipelines/123, project_id: 6941, "
            f"sha256: {self.digest}, source_sha: {self.state['source_sha']}" + "}"
        )
        for invalid in (
            marker.replace(self.digest, "f" * 64),
            marker.replace(self.state["source_sha"], "f" * 40),
        ):
            api = API(self.state)
            api.release["body"] = f"<!-- {p.MARKER} {invalid} -->"
            with self.subTest(marker=invalid), self.assertRaises(p.PublishError):
                self.publish(api)
            self.assertTrue(all(method == "GET" for method, _ in api.calls))
        self.dispatch.assert_not_called()

    def test_dispatch_failure_preserves_release_and_retry_notifies_without_upload(self):
        api = API()
        self.dispatch.side_effect = p.CatalogDispatchError("GitHub HTTP 403.")
        with self.assertRaises(p.CatalogDispatchError):
            self.publish(api)
        self.assertFalse(api.release["draft"])
        self.assertEqual(len(api.items), 1)
        api.calls.clear()
        self.dispatch.side_effect = None
        self.publish(api)
        self.assertFalse(any(method == "POST" for method, path in api.calls))
        self.assertEqual(self.dispatch.call_count, 2)

    def test_dispatch_failure_reports_published_release_and_recovery(self):
        for token in (None, "dispatch-fixture"):
            self.dispatch.side_effect = p.CatalogDispatchError(
                "Missing MARKET_CATALOG_DISPATCH_TOKEN." if token is None else "GitHub HTTP 403."
            )
            env = environment()
            if token:
                env["MARKET_CATALOG_DISPATCH_TOKEN"] = token
            api = API()
            with self.subTest(token_present=bool(token)), \
                    patch.dict(p.os.environ, env, clear=True), \
                    patch.object(p, "GitHub", return_value=api), \
                    patch.object(p, "artifact", return_value=p.artifact(self.root, self.state)), \
                    patch("sys.stderr", new_callable=io.StringIO) as stderr:
                self.assertEqual(p.main(), 1)
            self.dispatch.assert_called_with(token)
            self.assertFalse(api.release["draft"])
            self.assertIn("Release remains published", stderr.getvalue())
            self.assertIn("retry the latest protected-main publisher", stderr.getvalue())
            self.assertIn("Hourly catalog fallback remains", stderr.getvalue())
            self.assertNotIn("Publication incomplete", stderr.getvalue())

    def test_conflicting_retry_and_unmanaged_release_fail_before_writes(self):
        for change in (
            {"source_sha": "f" * 40}, {"sha256": "wrong"}, {"project_id": "other"},
        ):
            api = API({**self.state, "sha256": self.digest, **change})
            with self.assertRaises(p.PublishError):
                self.publish(api)
        api = API(self.state)
        api.release["body"] = "human release"
        with self.assertRaises(p.PublishError):
            self.publish(api)
        api = API(self.state)
        api.release["prerelease"] = True
        with self.assertRaises(p.PublishError):
            self.publish(api)
        self.dispatch.assert_not_called()

    def test_missing_anchor_or_wrong_repository_never_writes(self):
        for change in ({"full_name": "company/repo"}, {"archived": True}, {"disabled": True}):
            api = API()
            api.repo.update(change)
            with self.assertRaises(p.PublishError):
                self.publish(api)
            self.assertTrue(all(c[0] == "GET" for c in api.calls))
        api = API()
        api.tag = False
        with self.assertRaises(p.PublishError):
            self.publish(api)

    def test_failures_preserve_previous_assets(self):
        for stage in ("download", "upload", "patch", "confirm", "cleanup"):
            api = API(dict(self.state, pipeline_iid=11))
            old = asset(11, 2)
            api.items = [old]
            if stage == "download":
                api.bad_download = True
            else:
                api.failure = lambda method, path, stage=stage: (
                    (stage == "upload" and method == "POST" and "/assets?" in path)
                    or (stage == "patch" and method == "PATCH")
                    or (stage == "confirm" and path == "releases/1" and method == "GET")
                    or (stage == "cleanup" and method == "DELETE")
                )
            with self.subTest(stage=stage), self.assertRaises(p.PublishError):
                self.publish(api)
            self.assertIn(old, api.items)
            if stage != "cleanup":
                self.assertFalse(any(c[0] == "DELETE" for c in api.calls))
            self.dispatch.assert_not_called()

    def test_artifact_tampering_and_provenance(self):
        for filename, value in (
            (self.apk.name, b"tampered"), ("SHA256SUMS", b"wrong"),
            ("signer-sha256.txt", b"debug"), ("provenance.json", b"{}"),
        ):
            file = self.output / filename
            old = file.read_bytes()
            file.write_bytes(value)
            with self.subTest(filename=filename), self.assertRaises(p.PublishError):
                p.artifact(self.root, self.state)
            file.write_bytes(old)
        (self.output / "extra.apk").write_bytes(b"other")
        with self.assertRaises(p.PublishError):
            p.artifact(self.root, self.state)

    def test_debug_metadata_rejected(self):
        self.metadata["variantName"] = "debug"
        self.write_metadata()
        with self.assertRaises(p.PublishError):
            p.artifact(self.root, self.state)

    def test_wrong_archive_filename_rejected(self):
        self.metadata["elements"][0]["outputFile"] = "app-release.apk"
        self.write_metadata()
        with self.assertRaises(p.PublishError):
            p.artifact(self.root, self.state)

    def test_display_version_drops_sha_without_duplicate_pipeline(self):
        self.assertEqual(p.display_version("5.9.0-p12+aaaaaaaa", 12), "5.9.0-p12")
        self.assertEqual(p.display_version("5.9.0", 12), "5.9.0-p12")
        self.assertEqual(p.display_version("5.9.0-p12+aaaaaaaa", 11), "5.9.0-p11")

    def test_legacy_assets_still_cleaned_after_confirmation(self):
        api = API(dict(self.state, pipeline_iid=11))
        old = dict(asset(11, 2), name="GoTenna-p11.apk", label="GoTenna-p11.apk")
        api.items = [old]
        self.publish(api)
        self.assertNotIn(old, api.items)
        self.assertLess(api.calls.index(("GET", "releases/1")),
                        api.calls.index(("DELETE", "releases/assets/2")))

    def test_previous_filename_is_retained_during_migration(self):
        api = API(dict(self.state, pipeline_iid=11))
        old = {
            "id": 2, "name": "goTenna-5.8.4-p11.apk",
            "label": "goTenna-5.8.4-p11.apk", "state": "uploaded", "size": 3,
        }
        api.items = [old]
        self.publish(api)
        self.assertIn(old, api.items)
        self.assertTrue(any(a["name"] == "WearTAK-Plugin-goTenna-5.9.0-p12.apk"
                            for a in api.items))

    def test_redirect_strips_authentication_and_rejects_http(self):
        request = urllib.request.Request("https://api.github.com/asset",
                                         headers={"Authorization": "fixture"})
        handler = p.SafeRedirect()
        result = handler.redirect_request(request, None, 302, "", {}, "https://storage.example/a")
        self.assertIsNone(result.get_header("Authorization"))
        with self.assertRaises(p.PublishError):
            handler.redirect_request(request, None, 302, "", {}, "http://storage.example/a")

    def test_api_repository_url_has_no_trailing_slash(self):
        api = p.GitHub("fixture")
        for path in ("", "releases/tags/" + p.TAG):
            with patch.object(api.opener, "open", return_value=io.BytesIO(b'{}')) as call:
                api.request("GET", path)
                expected = "https://api.github.com/repos/" + p.REPO
                if path:
                    expected += "/" + path
                self.assertEqual(call.call_args.args[0].full_url, expected)
                self.assertEqual(
                    call.call_args.args[0].get_header("Authorization"), "Bearer fixture"
                )

    def test_publication_never_runs_git_or_changes_refs(self):
        api = API()
        with patch("subprocess.run", side_effect=AssertionError("No source synchronization")):
            self.publish(api)
        self.assertFalse(any("/git/" in path for method, path in api.calls if method != "GET"))
        self.assertIn("may not yet be mirrored", api.release["body"])


class CatalogDispatchTests(unittest.TestCase):
    def test_fixed_destination_payload_and_separate_authentication(self):
        response = MagicMock()
        response.__enter__.return_value.status = 204
        with patch.object(p.urllib.request.OpenerDirector, "open", return_value=response) as call:
            p.dispatch_market_catalog("catalog-only-token")
        request = call.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://api.github.com/repos/aegorsuch/weartak-wearos/"
            "actions/workflows/publish-market-catalog.yml/dispatches",
        )
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(json.loads(request.data), {"ref": "main"})
        self.assertEqual(request.get_header("Authorization"), "Bearer catalog-only-token")
        self.assertEqual(call.call_args.kwargs["timeout"], 30)

    def test_missing_token_never_connects(self):
        with patch.object(p.urllib.request.OpenerDirector, "open") as call:
            with self.assertRaisesRegex(p.CatalogDispatchError, "Missing MARKET_CATALOG_DISPATCH_TOKEN"):
                p.dispatch_market_catalog(None)
        call.assert_not_called()

    def test_failures_are_explicit_and_redacted(self):
        for failure in (
            urllib.error.HTTPError("https://example.invalid", 403, "secret-body", {}, None),
            urllib.error.URLError("secret-network-detail"),
            TimeoutError("secret-timeout-detail"),
        ):
            with self.subTest(failure=type(failure).__name__), \
                    patch.object(p.urllib.request.OpenerDirector, "open", side_effect=failure):
                with self.assertRaises(p.CatalogDispatchError) as caught:
                    p.dispatch_market_catalog("secret-token")
            self.assertNotIn("secret", str(caught.exception))
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with patch.object(p.urllib.request.OpenerDirector, "open", return_value=response):
            with self.assertRaisesRegex(p.CatalogDispatchError, "expected 204"):
                p.dispatch_market_catalog("secret-token")

    def test_redirects_refused_without_following_or_forwarding_token(self):
        opener = urllib.request.build_opener(p.RefuseRedirect())
        request = urllib.request.Request(
            "https://api.github.com/dispatches", data=b"{}", method="POST",
            headers={"Authorization": "Bearer catalog-only-token"},
        )
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status=status), \
                    patch.object(opener, "open") as follow:
                with self.assertRaises((p.CatalogDispatchError, urllib.error.HTTPError)):
                    opener.error(
                        "http", request, io.BytesIO(), status, "Redirect",
                        {"location": "https://example.invalid/dispatches"},
                    )
                follow.assert_not_called()


if __name__ == "__main__":
    unittest.main()
