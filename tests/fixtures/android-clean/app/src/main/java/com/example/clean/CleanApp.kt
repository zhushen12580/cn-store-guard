package com.example.clean

import android.app.Application
import com.umeng.commonsdk.UMConfigure

class CleanApp : Application() {

    override fun onCreate() {
        super.onCreate()
        UMConfigure.preInit(this, "clean-key", "official")
    }
}
