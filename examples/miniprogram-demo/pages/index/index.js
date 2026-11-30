Page({
  data: { stores: [], code: '' },

  onLoad() {
    // 一进页面就取位置，用来推荐附近门店
    wx.getLocation({
      type: 'gcj02',
      success: (res) => this.setData({ stores: [`${res.latitude},${res.longitude}`] })
    })
  },

  pasteCode() {
    wx.getClipboardData({
      success: (res) => this.setData({ code: res.data })
    })
  },

  pickPhoto() {
    wx.chooseMedia({ count: 1, mediaType: ['image'] })
  }
})
