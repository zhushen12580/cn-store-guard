package com.example.demo

import android.app.Application
import android.provider.Settings
import cn.jpush.android.api.JPushInterface
import com.tencent.bugly.crashreport.CrashReport
import com.umeng.commonsdk.UMConfigure

/**
 * 演示用的 Application：用户还没看到隐私弹窗，这里就初始化了第三方 SDK、
 * 读取了 Android ID。这是国内应用市场最常见的驳回原因，cn-store-guard 会把它们标红。
 */
class DemoApp : Application() {

    override fun onCreate() {
        super.onCreate()
        UMConfigure.init(this, "demo-umeng-key", "official", UMConfigure.DEVICE_TYPE_PHONE, "")
        CrashReport.initCrashReport(applicationContext, "demo-bugly-id", false)
        val deviceId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID)
        initPush(deviceId)
    }

    private fun initPush(alias: String) {
        JPushInterface.setDebugMode(false)
        JPushInterface.init(this)
    }
}
