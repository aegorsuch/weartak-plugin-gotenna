import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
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
    name = f"{p.ASSET_PREFIX}-5.8.4-p{iid}.apk"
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
                "versionCode": 5840012, "versionName": "5.8.4-p12+aaaaaaaa",
                "outputFile": "goTenna-5.8.4-5840012-release.apk",
            }],
        }
        self.write_metadata()

    def write_metadata(self):
        (self.output / "output-metadata.json").write_text(json.dumps(self.metadata))

    def publish(self, api):
        p.publish(
            api, self.state, *p.artifact(self.root, self.state),
            asset_prefix=p.ASSET_PREFIX,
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
        self.assertEqual(api.release["name"], f"{p.TITLE} (5.8.4-p12)")
        self.assertEqual(api.items[0]["name"], "WearTAK-Plugin-goTenna-5.8.4-p12.apk")
        self.assertEqual(api.items[0]["label"], api.items[0]["name"])
        self.assertIn(
            "https://github.com/aegorsuch/weartak-plugin-gotenna/releases/download/"
            "TAK.gov-Forge-CI-CD-Pipeline-Release/"
            "WearTAK-Plugin-goTenna-5.8.4-p12.apk",
            api.release["body"],
        )
        self.assertIn(self.state["source_sha"], api.release["body"])
        methods = [c[0] for c in api.calls]
        self.assertLess(methods.index("DOWNLOAD"), methods.index("PATCH"))
        self.publish(api)
        self.assertEqual(len(api.items), 1)

    def test_cleanup_only_older_owned_after_confirmation(self):
        api = API(dict(self.state, pipeline_iid=11))
        api.items = [asset(11, 2), dict(asset(10, 3), label="human"), asset(13, 4)]
        self.publish(api)
        self.assertEqual({a["id"] for a in api.items}, {3, 4, 100})
        self.assertLess(api.calls.index(("GET", "releases/1")),
                        api.calls.index(("DELETE", "releases/assets/2")))

    def test_older_pipeline_does_not_write(self):
        api = API(dict(self.state, pipeline_iid=13))
        self.publish(api)
        self.assertTrue(all(c[0] == "GET" for c in api.calls))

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
        for stage in ("download", "upload", "patch", "confirm"):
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
                )
            with self.subTest(stage=stage), self.assertRaises(p.PublishError):
                self.publish(api)
            self.assertIn(old, api.items)
            self.assertFalse(any(c[0] == "DELETE" for c in api.calls))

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
        self.assertEqual(p.display_version("5.8.4-p12+aaaaaaaa", 12), "5.8.4-p12")
        self.assertEqual(p.display_version("5.8.4", 12), "5.8.4-p12")
        self.assertEqual(p.display_version("5.8.4-p12+aaaaaaaa", 11), "5.8.4-p11")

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
        self.assertTrue(any(a["name"] == "WearTAK-Plugin-goTenna-5.8.4-p12.apk"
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


if __name__ == "__main__":
    unittest.main()
