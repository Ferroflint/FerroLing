plugins {
    id("com.android.application")
}

android {
    namespace = "com.zhangzy.ferro_ling"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.zhangzy.ferro_ling"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
}
