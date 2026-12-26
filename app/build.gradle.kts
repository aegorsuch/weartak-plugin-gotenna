plugins {
    id("com.android.application") version "8.7.2"
    id("org.jetbrains.kotlin.android") version "2.0.21"
}

android {
    namespace = "com.weartak.plugin.gotenna"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.weartak.plugin.gotenna"
        minSdk = 30
        targetSdk = 34
        manifestPlaceholders["pluginServicePermission"] = "com.weartak.plugin.permission.BIND_PLUGIN"
        // Same scheme as WearTAK (WEARTAK-239): CI builds get a unique, increasing versionCode
        // per GitLab pipeline so MDMs such as Knox Manage accept each upload, and a versionName
        // that identifies the pipeline and commit. Bump the base for each official vX.Y.Z[.B] tag.
        val baseVersionCode = 590
        val baseVersionName = "5.9.0"
        val ciPipelineIid = System.getenv("CI_PIPELINE_IID")?.toIntOrNull()
        if (ciPipelineIid != null) {
            if (ciPipelineIid !in 0..9999) {
                throw GradleException("CI_PIPELINE_IID $ciPipelineIid exceeds the versionCode pipeline range (0-9999).")
            }
            val sha = System.getenv("CI_COMMIT_SHORT_SHA") ?: "local"
            versionCode = baseVersionCode * 10000 + ciPipelineIid
            versionName = "$baseVersionName-p$ciPipelineIid+$sha"
        } else {
            versionCode = baseVersionCode
            versionName = baseVersionName
        }
        base.archivesName.set("goTenna-$baseVersionName-$versionCode")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = false
        }
        create("dev") {
            initWith(getByName("release"))
            applicationIdSuffix = ".dev"
            versionNameSuffix = "-dev"
            manifestPlaceholders["pluginServicePermission"] = "com.weartak.wearos.dev.permission.BIND_PLUGIN"
            signingConfig = null
            matchingFallbacks += listOf("release")
            val signingInputs = listOf(
                "WEARTAK_DEV_KEYSTORE_FILE",
                "WEARTAK_DEV_STORE_PASSWORD",
                "WEARTAK_DEV_KEY_ALIAS",
                "WEARTAK_DEV_KEY_PASSWORD",
            ).map { System.getenv(it)?.takeIf(String::isNotBlank) }
            if (signingInputs.any { it != null }) {
                if (signingInputs.any { it == null }) {
                    throw GradleException("Incomplete WearTAK Dev signing configuration")
                }
                val devVersionCode = System.getenv("WEARTAK_DEV_VERSION_CODE")?.toIntOrNull()
                if (devVersionCode == null || devVersionCode <= 0) {
                    throw GradleException("Signed Dev builds require a positive WEARTAK_DEV_VERSION_CODE")
                }
                signingConfig = signingConfigs.create("wearTakDev") {
                    storeFile = file(signingInputs[0]!!)
                    storePassword = signingInputs[1]
                    keyAlias = signingInputs[2]
                    keyPassword = signingInputs[3]
                }
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        buildConfig = true
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
        unitTests.all { test ->
            // Robolectric fetches its android-all jars from inside the test JVM, bypassing
            // Gradle's repositories, and Maven Central rate-limits the CI runners (HTTP 429).
            if (gradle.extra.has("takArtifactoryUrl")) {
                test.systemProperty("robolectric.dependency.repo.id", "takArtifactory")
                test.systemProperty("robolectric.dependency.repo.url", gradle.extra["takArtifactoryUrl"]!!)
                test.systemProperty("robolectric.dependency.repo.username", gradle.extra["takArtifactoryUser"]!!)
                test.systemProperty("robolectric.dependency.repo.password", gradle.extra["takArtifactoryPassword"]!!)
            }
        }
    }
}

androidComponents {
    onVariants(selector().withBuildType("dev")) { variant ->
        System.getenv("WEARTAK_DEV_VERSION_CODE")?.toIntOrNull()?.let { code ->
            variant.outputs.forEach { it.versionCode.set(code) }
        }
    }
}

apply(from = rootProject.file("gradle/weartak-sideload-debug.gradle"))
apply(from = rootProject.file("gradle/weartak-sideload-production.gradle"))

dependencies {
    debugImplementation(files("libs/weartak-plugin-sdk-debug.aar"))
    releaseImplementation(files("libs/weartak-plugin-sdk-release.aar"))
    add("devImplementation", files("libs/weartak-plugin-sdk-release.aar"))
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.13")
}
