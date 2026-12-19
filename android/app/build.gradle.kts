import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Phone notifications need the owner's Firebase client config (app/google-services.json, kept out of git). Without it the app still
// builds and runs; it just reports notifications as unavailable.
if (file("google-services.json").exists()) apply(plugin = "com.google.gms.google-services")

// Signing keys live OUTSIDE the repo (~/.kyn-android by default). Without them a debug-signed build is made.
val keyDir = file(System.getenv("KYN_KEY_DIR") ?: "${System.getProperty("user.home")}/.kyn-android")
val keyProps = Properties().apply { file("$keyDir/keystore.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) } }

android {
    namespace = "com.dienamicengine.killyourneighbor"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.dienamicengine.kyn"
        minSdk = 24
        targetSdk = 36
        versionCode = 5
        versionName = "1.4"
        // For testing only: ./gradlew -PkynWs=ws://10.0.2.2:8799/ws points the app at a server on the dev machine (the emulator's
        // name for it). Without the property the app always uses the live server, and cleartext traffic stays off.
        val wsOverride = (project.findProperty("kynWs") as String?)?.takeIf { it.isNotBlank() }
        buildConfigField("String", "WS_URL", "\"${wsOverride ?: "wss://play.dienamic-engine.com/ws"}\"")
        manifestPlaceholders["cleartext"] = (wsOverride?.startsWith("ws://") == true).toString()
    }

    signingConfigs {
        if (keyProps.getProperty("STORE_PASS") != null) {
            create("release") {
                // STORE_FILE may point at any keystore (an absolute path); by default it is keystore.jks next to the properties
                storeFile = file(keyProps.getProperty("STORE_FILE") ?: "$keyDir/keystore.jks")
                storePassword = keyProps.getProperty("STORE_PASS")
                keyAlias = keyProps.getProperty("KEY_ALIAS")
                keyPassword = keyProps.getProperty("KEY_PASS") ?: keyProps.getProperty("STORE_PASS")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfigs.findByName("release")?.let { signingConfig = it }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true; buildConfig = true }
    testOptions { unitTests.isReturnDefaultValues = true }
}

dependencies {
    val bom = platform("androidx.compose:compose-bom:2024.09.00")
    implementation(bom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.9.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.6")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.6")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.google.zxing:core:3.5.3")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    implementation(platform("com.google.firebase:firebase-bom:33.5.1"))
    implementation("com.google.firebase:firebase-messaging")
    debugImplementation("androidx.compose.ui:ui-tooling")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.8.1")
}
