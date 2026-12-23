import { errMsg, login, pingServer, setBaseUrl, setSession, DEFAULT_BASE } from '../common/Api';

@Component
export struct LoginView {
  @StorageLink('baseUrl') baseUrl: string = DEFAULT_BASE;
  @State user: string = 'kaoyan';
  @State pass: string = '';
  @State loading: boolean = false;
  @State err: string = '';
  @State testing: boolean = false;
  @State testMsg: string = '';

  private async doLogin(): Promise<void> {
    if (this.loading) {
      return;
    }
    if (this.user.trim().length === 0 || this.pass.length === 0) {
      this.err = '请输入用户名和密码';
      return;
    }
    this.loading = true;
    this.err = '';
    try {
      setBaseUrl(this.baseUrl);
      const r = await login(this.user.trim(), this.pass);
      setSession(r.token, r.username);
    } catch (e) {
      this.err = '登录失败：' + errMsg(e as Object);
    }
    this.loading = false;
  }

  private async doPing(): Promise<void> {
    if (this.testing) {
      return;
    }
    this.testing = true;
    this.testMsg = '测试中…';
    try {
      setBaseUrl(this.baseUrl);
      const p = await pingServer();
      this.testMsg = '可达 ✓ ' + p.ts;
    } catch (e) {
      this.testMsg = '不可达：' + errMsg(e as Object);
    }
    this.testing = false;
  }

  build() {
    Column() {
      Column() {
        Text('StudyPath')
          .fontSize(34)
          .fontWeight(FontWeight.Bold)
          .fontColor('#1c2333')
        Text('考研刷题 · 随时连线家服')
          .fontSize(15)
          .fontColor('#6b7280')
          .margin({ top: 6, bottom: 28 })

        Text('服务器地址').fontSize(13).fontColor('#6b7280').width('100%')
        TextInput({ text: this.baseUrl, placeholder: 'https://your-host/kaoyan' })
          .onChange((v: string) => {
            this.baseUrl = v;
          })
          .height(48)
          .margin({ top: 6, bottom: 14 })
        Row() {
          Button(this.testing ? '测试中' : '测试连接')
            .buttonStyle(ButtonStyleMode.NORMAL)
            .height(36)
            .fontSize(14)
            .onClick(() => {
              this.doPing();
            })
          Text(this.testMsg)
            .fontSize(13)
            .fontColor(this.testMsg.startsWith('可达') ? '#15803d' : '#9ca3af')
            .margin({ left: 12 })
            .layoutWeight(1)
        }.width('100%').margin({ bottom: 18 })

        Text('用户名').fontSize(13).fontColor('#6b7280').width('100%')
        TextInput({ text: this.user, placeholder: 'kaoyan' })
          .onChange((v: string) => {
            this.user = v;
          })
          .height(48)
          .margin({ top: 6, bottom: 14 })

        Text('密码').fontSize(13).fontColor('#6b7280').width('100%')
        TextInput({ text: this.pass, placeholder: '密码' })
          .type(InputType.Password)
          .onChange((v: string) => {
            this.pass = v;
          })
          .onSubmit(() => {
            this.doLogin();
          })
          .height(48)
          .margin({ top: 6, bottom: 8 })

        if (this.err.length > 0) {
          Text(this.err)
            .fontSize(13)
            .fontColor('#dc2626')
            .width('100%')
            .margin({ bottom: 8 })
        }

        Button(this.loading ? '登录中…' : '登录')
          .width('100%')
          .height(48)
          .fontSize(17)
          .fontWeight(FontWeight.Medium)
          .backgroundColor('#2f6fed')
          .margin({ top: 10 })
          .onClick(() => {
            this.doLogin();
          })
      }
      .width('86%')
      .constraintSize({ maxWidth: 520 })
      .padding(32)
      .backgroundColor(Color.White)
      .borderRadius(20)
      .shadow({ radius: 24, color: '#14000000', offsetY: 8 })
    }
    .width('100%')
    .height('100%')
    .justifyContent(FlexAlign.Center)
    .backgroundColor('#f2f4f8')
  }
}
