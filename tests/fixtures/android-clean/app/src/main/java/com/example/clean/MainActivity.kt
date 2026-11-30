package com.example.clean

import android.os.Bundle
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import com.umeng.commonsdk.UMConfigure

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

    // 用户点击同意之后才正式初始化友盟。
    private fun onAgreed() {
        UMConfigure.init(this, "clean-key", "official", UMConfigure.DEVICE_TYPE_PHONE, "")
    }
}
