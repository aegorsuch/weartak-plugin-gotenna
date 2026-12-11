# goTenna WearTAK plugin

## Purpose and Capabilities

WearTAK plugin foundation for future goTenna radio integration. The app implements the WearTAK
plugin binding contract and reports radio support as unavailable. It does not scan for, pair with,
or send data to radios. Open **Plugins > goTenna** in WearTAK for its hosted status page;
the plugin does not expose a separate launcher activity.
The app label is **WearTAK Plugin goTenna** (debug: **WearTAK Plugin goTenna Dev**);
the debug plugin menu name is **goTenna Dev**. Its icon uses the official [goTenna logo image](https://cdn.shopify.com/s/files/1/0149/5551/1856/files/gotenna_fb_logo.png?19589)
published on [gotenna.com](https://gotenna.com/), preserved at its original proportions and colors.

## Status

Integration foundation only: `GoTennaRadioIntegration.status()` reports `connected = false`
and radio transport as not implemented. Hosted status and local refresh are implemented;
radio discovery, pairing and data transport are not. Base version is `5.9.0`.
CI signing and publication configuration is documented below; repository configuration
alone does not establish a successful release or device validation.

### Changelog

- **5.9.0-p43** - Restored signed TAK.gov APK publication to GitHub by recovering
  malformed release metadata; fixed GitHub CI Android SDK setup. Package identity
  and production signing unchanged. Radio transport remains unavailable.

## Point of Contacts

No named maintainer or support contact is documented in this repository.
Canonical project: [TAK.gov Forge](https://git.tak.gov/weartak-plugins/weartak-plugin-gotenna).

## Ports Required

No runtime TCP/UDP ports are required by the current plugin implementation.
Host communication uses Android Binder IPC protected by the signature-level
`com.weartak.plugin.permission.BIND_PLUGIN` permission. The plugin manifest requests
neither Internet nor Bluetooth permissions; radio transport is not implemented.
Build and CI network destinations are documented under [TAK.gov Forge CI](#takgov-forge-ci)
and [GitHub CI and releases](#github-ci-and-releases).

## Equipment Required

A Wear OS watch is required by the manifest's `android.hardware.type.watch` feature,
with Android API 30 or later (`minSdk = 30`). A compatible WearTAK host must support
plugin discovery, hosted cards and the shared ACTION contract, and must have a
signing certificate matching the plugin. Build prerequisites are listed under
[Build and test](#build-and-test).

## Equipment Supported

The declared platform target is Wear OS watches, with compile/target SDK 34 and
minimum API 30. Specific watch models and device-tested compatibility are not
documented. No goTenna radio models are currently supported by this implementation.
Inspection of the separate ATAK plugin does not establish Wear OS radio support.

## Compilation

### Build and test

Requires JDK 17, Android SDK, and compatible SDK AARs built as described in
[`app/libs/README.md`](app/libs/README.md). AARs are ignored, not committed:

```powershell
.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug
```

WearTAK SDK AAR dependencies must include the shared ACTION contract. No signing key or signing
credentials are included; release signing may be configured externally using the existing
`WEARTAK_SIGNING_PROPERTIES` convention.

Versioning matches WearTAK (WEARTAK-239): local builds use versionName `5.9.0`
and versionCode `590`. Forge builds use `5.9.0-p<IID>+<sha>` and
`590 * 10000 + CI_PIPELINE_IID`, with IID restricted to `0..9999`.
APK archive names use `goTenna-5.9.0-<versionCode>`.

### TAK.gov Forge CI

Canonical source is `weartak-plugins/weartak-plugin-gotenna` on TAK.gov Forge,
default branch `main`. `.gitlab-ci.yml` verifies merge requests, branch pushes,
tags and manual branch/tag pipelines. Push pipelines are suppressed when an open
merge request already provides coverage. A Linux Docker/Kubernetes runner must
be able to pull the digest-pinned Android 34 image and reach GitHub, Google's
Android/Maven repositories, Maven Central and Gradle distribution services.
The image supplies JDK 21 (supported by Gradle 8.10.2), Android SDK 34 and
build-tools 34.0.0. Java/Kotlin bytecode still targets Java 17.

Forge builds the same public, commit-pinned SDK as GitHub CI, verifies its checkout,
runs SDK debug/release unit tests and assemblies, then stages both SDK AARs.
It runs plugin debug/release unit tests, assemblies and lint. Dependency checkout
or build failures fail the job; no prebuilt AAR fallback is used. Verification
retains only JUnit, test and lint reports for 14 days. Signing files and SDK
binaries are never uploaded. Publisher policy tests run without credentials or network.

Gradle jobs use the shared `devsecops/gitlab-ci-common` Artifactory token service
to exchange the job identity for a transient token. The existing root Android image
uses `.artifactory_service_create_token_bash`; no launcher init script is installed.
Plugin settings put TAK Artifactory first when credentials are available, and
Robolectric uses the same repository inside its test JVM. The SDK checkout must
also provide compatible repository settings; plugin settings do not configure it.
Logs should report `Token exchange successful` and `takArtifactory for plugins: enabled`
without printing credentials. If token exchange reports a first-login requirement,
sign in to `https://artifacts.tak.gov` once and retry the failed job.

#### Production signing (Sextant/LACE shared key)

After verification passes, `main_release` runs only on protected default-branch
pushes in the canonical Forge project. It uses the same inherited protected,
masked `weartak-plugins` group variables as Sextant and LACE:
`WEARTAK_RELEASE_KEYSTORE_B64`, `RELEASE_STORE_PASSWORD`, `RELEASE_KEY_ALIAS`
and `RELEASE_KEY_PASSWORD`. Missing inputs fail the job; no new key or debug
fallback is allowed. No variables or credentials are provisioned by this change.

The existing Gradle signing helper is identical to Sextant/LACE. The job decodes
the approved key into restrictive temporary files, maps credentials into its
`WEARTAK_RELEASE_*` environment contract, and removes temporary files on exit
and in `after_script`. Debug tracing is refused. Secrets are not written into
properties values or passed as command-line arguments.

`apksigner` must verify exactly the production signer pinned by Sextant/LACE:

```text
1579b600cd84e619e76a91c2db6b031938c999bc2aad926b9a51ec2b166d348d
```

The job also rejects a debuggable APK. Only after these checks pass does it
retain `verified-release/` for 30 days: signed APK, SHA256SUMS, public signer
fingerprint, Gradle metadata and pipeline/source provenance. This establishes
signing compatibility with the reference production
certificate, not device installation, host version compatibility or radio support.
Unprotected branches, merge requests and tags never run production signing.

#### Personal GitHub rolling release

The intended destination is the personal repository
[`aegorsuch/weartak-plugin-gotenna`](https://github.com/aegorsuch/weartak-plugin-gotenna),
not a company repository. `publish_github_main` runs after successful verification
and signing, only for protected canonical `main` pushes. Its resource group
`gotenna-github-main` serializes writers, and the job is not interruptible.
It consumes only `main_release` artifacts, checks APK SHA-256, signer attestation,
application/release metadata and exact source/pipeline provenance before any write.

The publisher requires the fixed anchor tag
`TAK.gov-Forge-CI-CD-Pipeline-Release` already present in the personal mirror.
It never creates or moves tags or pushes source commits. Like the LACE publisher,
it publishes only the verified `main_release` APK; source mirroring is separate.
The release identifies the authoritative canonical source commit even when that
commit has not yet been mirrored to GitHub.

The stable rolling release is titled **TAK.gov Forge CI/CD Pipeline Release
(5.9.0-p<IID>)**, with asset
`WearTAK-Plugin-goTenna-5.9.0-p<IID>.apk`, marked Latest.
Download it from the
[latest release](https://github.com/aegorsuch/weartak-plugin-gotenna/releases/latest).
Display names omit commit metadata without duplicating the pipeline suffix.
Provenance identifies source SHA, pipeline URL, APK digest,
version and signer. New releases stay draft until the uploaded APK is downloaded
and size/hash verified. Existing assets remain until release confirmation; only
older assets owned by this publisher are removed. The previous `goTenna-...`
asset naming is not considered publisher-owned and is retained during migration.
Newer pipelines cannot be replaced by older ones. Human releases/assets and
conflicting retries are refused.

Ownership markers normally contain JSON. Recovery also accepts the observed
unquoted marker format only with its exact field order, canonical pipeline URL,
matching project ID, positive pipeline IDs and full SHA-256/source hashes.
Successful publication rewrites it as JSON; malformed markers still fail before
any release write, and newer-pipeline and conflicting-retry guards remain active.

**Secure setup (operator only; this implementation changes no credentials/settings):**
Reuse an already approved credential only if it is authorized for this exact
personal repository. Provide it as `GOTENNA_GITHUB_TOKEN`, protected, masked,
hidden, expansion disabled, environment scope `*`. A fine-grained PAT needs
Contents read/write for release publication,
with only `aegorsuch/weartak-plugin-gotenna` selected. Project-specific
`SEXTANT_GITHUB_TOKEN` and `LACE_GITHUB_TOKEN` are not inherited by GoTenna;
their presence does not establish access to this repository. Do not copy secret
values between projects or widen their access without approval.

Create the fixed anchor only through an approved operator action on an existing,
reviewed commit in the personal mirror. Its source archives describe that fixed
anchor, not necessarily the APK source; release provenance is authoritative.
Missing token/anchor or failed access checks fail publication explicitly. Once
prerequisites exist, retry the latest protected-main publisher (older artifacts
may be stale/expired), without bypassing signing or test gates.

After confirmed stable APK publication and cleanup of older owned assets, the
publisher requests an immediate catalog refresh in `aegorsuch/weartak-wearos`
through `publish-market-catalog.yml` on `main`. Stale/skipped pipelines and failed
publications never notify; GitHub debug prereleases do not use this hook.
Catalog membership remains curated, signer/checksum validation stays required,
and the hourly fallback remains unchanged. Dispatch acceptance means queued,
not completed: Actions queue time and catalog workflow runtime still apply.

**Catalog dispatch setup (operator only):** Create a separate
[fine-grained PAT](https://github.com/settings/personal-access-tokens/new)
restricted to `aegorsuch/weartak-wearos`, with **Actions: write**. Supply it as
`MARKET_CATALOG_DISPATCH_TOKEN` in
[canonical GitLab CI/CD variables](https://git.tak.gov/weartak-plugins/weartak-plugin-gotenna/-/settings/ci_cd),
protected, masked, hidden, expansion disabled, environment scope `*`.
Do not reuse or broaden `GOTENNA_GITHUB_TOKEN`. The dispatch destination/ref are
fixed, redirects are refused, timeout is 30 seconds, and HTTP 204 is required.
Missing dispatch credentials or a failed request explicitly fail the publisher
job **after publication**; the release remains published. Correct credentials or
connectivity, then retry the latest protected-main publisher while its verified
artifacts remain available. A verified same-pipeline retry can dispatch again
without another APK upload. Hourly fallback still applies if notification fails.

Run focused offline publisher tests:

```powershell
python -m unittest discover -s ci\tests -v
```

The GitHub debug prerelease below is not a production artifact substitute.

### GitHub CI and releases

`.github/workflows/ci.yml` runs unit tests, debug assembly and Android lint for pushes,
pull requests and manual runs. Pushing a `v*` tag publishes the verified debug APK and
SHA-256 checksum as a GitHub **prerelease**, only after those checks pass.
No vendor APK or analysis artifact is published.

**SDK source pin:** CI defaults to the published repository/revision below.
Override with repository variables `WEARTAK_SDK_REPOSITORY`
(GitHub `owner/repo`) and `WEARTAK_SDK_REVISION` (full published commit SHA
including ACTION and v3 support). The default SDK source is public; no custom token
or private-repository access is required. Checkout uses the ordinary workflow token
without persisting credentials, and verifies HEAD against the pin. Only private
repository overrides need authorized read-only `WEARTAK_SDK_READ_TOKEN`; fork pull
requests do not receive that optional secret. CI builds/tests the pinned SDK before the app.
Missing configuration produces an actionable PR/push notice and skips app validation;
it never counts as a successful app build. Tag publication explicitly fails until the
SDK is published/configured and app checks pass. No local binary fallback is used.
The host-compatible ACTION SDK is now published; use these verified values:

```text
WEARTAK_SDK_REPOSITORY=aegorsuch/weartak-plugin-sdk
WEARTAK_SDK_REVISION=e2ee52402cf5738e86e43c3f6f1ce1594bd6e5ec
```

See the [published SDK merge commit](https://github.com/aegorsuch/weartak-plugin-sdk/commit/e2ee52402cf5738e86e43c3f6f1ce1594bd6e5ec).
Remote repository variables have not been set by this implementation.

The attached APK is explicitly development-only, signed with a CI-generated Android debug
key, not a production certificate. WearTAK's signature binding permission requires matching
host/plugin certificates. CI debug keys are ephemeral and will not match a normal installed
host or prior CI build. Production releases require externally supplied matching WearTAK
signing credentials and a separate production-signing release configuration; this automation
does not pretend to provide either.

The reusable `release-testing.yml` workflow creates an idempotent release-testing issue after
publication, or can be run manually with a published tag. Set repository variable
`RELEASE_TESTER` to an eligible GitHub username to assign it. Actions must have permission to
create issues and releases, and Issues must be enabled. Tag pushes and remote workflow execution
have not been performed as part of local implementation.

## Developer Notes

### Hosted WearTAK UI

The service advertises `hostedMainUi = true` and `externalMainActivity = false`.
`getMainUiSchema()` provides a `STATUS` card explaining the unavailable transport
and an SDK `ACTION` card labeled **Refresh status**.
`gotenna.refresh` is a local-only action through `invokeMainUiAction()` that notifies
the host to reload UI state and plugin status; it never scans for or connects to a radio.
Unknown actions report a plugin error. Refresh after shutdown is rejected.
V3 host initialization delegates to the same lifecycle path; no PCM subscription
or additional radio capability is enabled.

Interactive cards use `MainUiActionContract.createContent` from the shared WearTAK SDK;
no custom state bindings or unsupported radio controls are advertised. STATUS
title/subtitle contain the complete explanation; the host need not interpret opaque
state Bundle keys. The action is dispatched only on an explicit user tap.
Host discovery, signature-compatible installation, and hosted-card rendering must be
available in WearTAK to display the page, including support for the shared `ACTION`
contract. SDK source configuration and local validation provenance are documented in
[`app/libs/README.md`](app/libs/README.md).

### What APK inspection established

Local, read-only inspection of goTenna-supplied ATAK plugin 2.4.0 (`com.gotenna.atak`) established:

- Plugin targets ATAK 5.7.0 CIV and registers `com.gotenna.atak.plugin.GoTennaLifecycle`.
- Manifest requests Bluetooth permissions, among other ATAK app permissions.
- DEX metadata includes GoTenna ATAK components, radio-manager and IPC-related classes.
- APK also contains SQLiteCipher and versioned GoTenna database assets.

These are observations about the ATAK plugin, not a documented WearTAK transport contract. Inspection
did not establish a supported GoTenna Wear OS SDK or radio protocol. This app therefore does not
guess at Bluetooth services, commands, pairing, encryption, or message formats. Obtain a vendor
SDK/API or protocol specification before implementing transport behavior.

The APK and its decompiled contents are not part of this repository.

## License

This repository includes the [GNU General Public License, version 3](LICENSE).
This README reformat does not change that license. The separate WearTAK SDK and
third-party assets, including the goTenna logo linked above, remain subject to their
respective licensing terms; this section does not relicense them.
