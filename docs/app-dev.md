# StudyPath 鸿蒙 App 开发/构建说明

> 工程：`app/`（纯血鸿蒙 ArkTS，Stage 模型，API 26 / HarmonyOS 7.0）
> 基线：由 DevEco Studio 自带 `previewProjectTemplate` 改造而来。
> 目标设备：鸿蒙平板（MatePad Pro 2025 13.2″，横屏双栏为主）/ 鸿蒙手机（兼容）。

## 1. 目录结构

```
app/
├─ AppScope/app.json5                 bundleName=com.studypath.kaoyan, label=StudyPath
├─ build-profile.json5                compatibleSdkVersion / targetSdkVersion = 26.0.0（纯版本号）
└─ entry/src/main/
   ├─ module.json5                    requestPermissions: ohos.permission.INTERNET
   ├─ ets/entryability/EntryAbility.ets   启动时读 preferences（baseUrl/token/username）→ AppStorage
   ├─ ets/common/Api.ets             全部 HTTP 接口 + 模型 + http 拉图转 PixelMap
   ├─ ets/common/LocalOverrides.example.ets  私有默认后端地址模板（复制为 LocalOverrides.ets）
   ├─ ets/common/Theme.ets           配色常量
   ├─ ets/components/MathView.ets    KaTeX 渲染 Web 块（javaScriptProxy 回传高度）+ PlainView
   ├─ ets/views/LoginView.ets        登录（服务器地址/账号/密码 + 测试连接）
   ├─ ets/views/HomeView.ets         首页（统计卡、今日任务、政治每日知识点、下一步推荐）
   ├─ ets/views/BooksView.ets        书 → 章/节 → 题列表（筛选：全部/未做/错题/收藏 + 660 填空/选择）
   ├─ ets/views/QuestionDetailView.ets 题目详情（题干/答案与解析/会了/模糊/错题/收藏/看原页）
   ├─ ets/views/PageViewer.ets       原页查看（双指缩放、拖动）
   ├─ ets/views/WordsView.ets        英语单词（看英文→翻面→认识/模糊/不认识）
   ├─ ets/views/EssayView.ets        每周作文模板句（默写/背诵双模式 + 上周/下周）
   ├─ ets/views/PoliticsView.ets     政治每日知识点 + 往期
   ├─ ets/views/SettingsView.ets     设置（改后端地址、测试连接、退出登录）
   ├─ ets/pages/Index.ets            根页面：未登录→LoginView；已登录→左侧导航栏 + 内容区
   └─ resources/rawfile/katex.html + katex/（KaTeX 0.16.22 离线包）
```

## 2. 构建前：配置自己的后端地址

```bash
cd app/entry/src/main/ets/common
cp LocalOverrides.example.ets LocalOverrides.ets
# 编辑 LocalOverrides.ets，把 PRIVATE_DEFAULT_BASE 换成你自己的后端地址
```

> ⚠️ `LocalOverrides.ets` 已在 `.gitignore` 中忽略，只留本机；不要把真实域名/IP 写进仓库。
> 也可以在 App 登录页/设置页里随时修改服务器地址，无需重新打包。

## 3. 命令行构建（无需打开 IDE）

```bash
cd app
D="<DevEco Studio 安装目录>"
export PATH="$D/tools/node:$D/tools/ohpm/bin:$D/tools/hvigor/bin:$PATH"
export DEVECO_SDK_HOME="$D/sdk"
"$D/tools/hvigor/bin/hvigorw.bat" assembleHap --no-daemon --product default
# 产物: entry/build/default/outputs/default/entry-default-unsigned.hap （未签名，真机装不上）
```

注意：如果本机有全局 HTTP 代理，先 `unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy`，避免 hvigor/ohpm 请求被代理干扰。

## 4. 真机调试

1. 平板/手机开启「开发者选项 → USB 调试」，用数据线连电脑（`hdc list targets` 应能看到设备；也支持无线调试）。
2. DevEco Studio 打开 `app/` 工程。
3. 菜单 **File → Project Structure → Signing Configs**：登录华为账号，勾选 **Automatically generate signature**（调试证书自动生成）。
4. 顶部选真机 + `entry`，点 **Run**；首次安装需在设备上确认。
5. App 登录页填写服务器地址（默认来自 `LocalOverrides.ets`）、账号与密码（你部署后端时设置的密码）。
6. 真机首启如果请求失败，先在登录页点「测试连接」看 `<后端地址>/api/ping` 是否可达。

> ⚠️ 自动签名生成的 `.sign/`、`sign-config.json5`、证书/Profile（`*.p12/*.p7b/*.cer`）已在 `.gitignore` 中忽略，**严禁提交到 Git**！

## 5. 已知注意

- 签名配置只有 IDE 自动签名会写；命令行构建出来的是 unsigned HAP。
- 词库/作文句/政治知识点是 `server/seeds/` 下的种子数据，可按需替换。
- 数学公式依赖 Web 组件 + 本地 KaTeX；若某页公式渲染异常，点「看原页」对照书页图片。
- `build-profile.json5` 里的 `compatibleSdkVersion/targetSdkVersion` 必须写纯版本号（如 `26.0.0`），不要写 `26.0.1(26)` 这类带 API 的写法。
