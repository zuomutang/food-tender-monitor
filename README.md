# 食材招标 · 平顶山及周边

面向机关、事业单位、医院、养老机构、学校、企业等采购单位的食材招标监测与读标工具。

[下载 Windows x64 便携版](https://github.com/zuomutang/food-tender-monitor/releases/latest/download/FoodTender-Windows-x64.zip) · [版本与校验值](https://github.com/zuomutang/food-tender-monitor/releases) · [小W跨设备协作说明](TESTING.md) · [问题反馈](https://github.com/zuomutang/food-tender-monitor/issues)

### 开始使用
下载 Releases 中的 FoodTender-Windows-x64.zip，完整解压至可写的新目录，双击 start.bat。无需预装 Python。保留终端窗口，在自动打开的本机网页输入窗口中的初始密码。端口从 8080 到 8089 自动选择。

GitHub 的 Code → Download ZIP 只包含源码。源码版需安装 Python 3.12 并用 pip install -r requirements.txt 安装依赖。使用 python -m unittest test_v3 test_v4 test_v41 执行离线测试。

### 数据边界
采集异常或 403 表示覆盖不完整。投标时间、材料要求须复核原公告及补遗。不要向公开仓库上传运行后的文件夹、企业资料、真实标书、密码、数据库或通知地址。云端采购监测仅适用于独立私有环境。

### 维护
当前功能版本 V4.1。主分支程序变更会运行 Windows 离线测试，成功后生成以构建号标记的发行版。仅文档更新不触发发版。修复请关联 Issue，并由另一台设备复测。
