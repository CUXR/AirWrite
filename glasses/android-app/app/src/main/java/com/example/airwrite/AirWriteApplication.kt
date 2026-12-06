package com.example.airwrite

import android.app.Application
import com.ffalcon.mercury.android.sdk.MercurySDK

class AirWriteApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        MercurySDK.init(this)
    }
}
