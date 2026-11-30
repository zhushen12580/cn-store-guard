Page({
  data: { showPrivacy: false },

  onLoad() {
    wx.onNeedPrivacyAuthorization((resolve) => {
      this.resolvePrivacy = resolve
      this.setData({ showPrivacy: true })
    })
  },

  onAgree() {
    this.resolvePrivacy({ buttonId: 'agree-btn', event: 'agree' })
    this.setData({ showPrivacy: false })
  },

  locate() {
    wx.getLocation({ type: 'gcj02' })
  }
})
