package com.example.demo

import android.os.Bundle
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import com.amap.api.location.AMapLocationClient

class MainActivity : AppCompatActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        showPrivacyDialog()
    }

    private fun showPrivacyDialog() {
        AlertDialog.Builder(this)
            .setTitle(R.string.privacy_title)
            .setMessage(R.string.privacy_message)
            .setCancelable(false)
            .setPositiveButton("同意") { _, _ -> onAgreed() }
            .setNegativeButton("不同意") { _, _ -> finish() }
            .show()
    }

    // 用户点击同意之后才初始化定位，这部分是合规写法；读应用列表和剪贴板仍需在隐私政策中说明。
    private fun onAgreed() {
        AMapLocationClient.updatePrivacyShow(this, true, true)
        AMapLocationClient.updatePrivacyAgree(this, true)
        val client = AMapLocationClient(applicationContext)
        client.startLocation()
        val apps = packageManager.getInstalledPackages(0)
        val clip = (getSystemService(CLIPBOARD_SERVICE) as android.content.ClipboardManager).primaryClip
    }
}
