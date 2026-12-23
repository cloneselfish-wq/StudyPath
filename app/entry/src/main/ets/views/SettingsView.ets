import { clearSession, errMsg, pingServer, setBaseUrl, DEFAULT_BASE } from '../common/Api';
import { C_BG, C_CARD, C_GREEN, C_RED, C_SUB, C_TEXT } from '../common/Theme';

@Component
export struct SettingsView {
  @StorageLink('baseUrl') baseUrl: string = DEFAULT_BASE;
  @StorageLink('username') username: string = '';
  @State testMsg: string = '';
  @State testing: boolean = false;
  @State saved: string = '';

  private async doPing(): Promise<void> {
    if (this.testing) {
      return;
    }
    this.testing = true;
    this.testMsg = '测试中…';
    setBaseUrl(this.baseUrl);
    try {
      const p = await pingServer();
      this.testMsg = '可达 ✓ ' + p.ts;
    } catch (e) {
      this.testMsg = '不可达：' + errMsg(e as Object);
    }
    this.testing = false;
  }

  build() {
    Column() {
      Text('设置').fontSize(26).fontWeight(FontWeight.Bold).fontColor(C_TEXT).width('100%')
      Column() {
        Text('当前账号').fontSize(13).fontColor(C_SUB)
        Text(this.username.length > 0 ? this.username : '未登录').fontSize(18).fontColor(C_TEXT).margin({ top: 4 })

        Text('后端地址').fontSize(13).fontColor(C_SUB).margin({ top: 22 })
        TextInput({ text: this.baseUrl, placeholder: 'https://your-host/kaoyan' })
          .height(48).margin({ top: 6 })
          .onChange((v: string) => {
            this.baseUrl = v;
          })
        Row({ space: 10 }) {
          Button(this.testing ? '测试中' : '测试连接').buttonStyle(ButtonStyleMode.NORMAL).height(40).fontSize(14)
            .onClick(() => {
              this.doPing();
            })
          Button('保存地址').buttonStyle(ButtonStyleMode.NORMAL).height(40).fontSize(14).onClick(() => {
            setBaseUrl(this.baseUrl);
            this.saved = '已保存：' + this.baseUrl;
          })
          Text(this.testMsg.length > 0 ? this.testMsg : this.saved).fontSize(13)
            .fontColor(this.testMsg.startsWith('不可达') ? C_RED : C_GREEN).layoutWeight(1)
        }.width('100%').margin({ top: 12 })

        Text('StudyPath 0.1.0 · 纯血鸿蒙（API 26）· 自用真机版').fontSize(13).fontColor(C_SUB)
          .margin({ top: 26 })

        Button('退出登录').height(44).width(160).fontSize(15).fontColor(C_RED).backgroundColor('#fdecec')
          .margin({ top: 26 })
          .onClick(() => {
            clearSession();
          })
      }
      .alignItems(HorizontalAlign.Start)
      .width('100%')
      .constraintSize({ maxWidth: 640 })
      .padding(26)
      .backgroundColor(C_CARD)
      .borderRadius(16)
      .margin({ top: 18 })
    }
    .width('100%')
    .height('100%')
    .padding({ left: 28, right: 28, top: 24, bottom: 24 })
    .backgroundColor(C_BG)
    .alignItems(HorizontalAlign.Start)
  }
}
