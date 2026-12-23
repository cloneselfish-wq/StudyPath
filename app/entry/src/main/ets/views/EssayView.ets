import { apiEssay, apiGradeEssay, errMsg, EssayItem } from '../common/Api';
import {
  C_BG, C_CARD, C_CHIP, C_GREEN, C_GREEN_BG, C_LINE, C_PRIMARY, C_PRIMARY_BG, C_RED, C_RED_BG, C_SUB, C_TEXT
} from '../common/Theme';

function normEn(s: string): string {
  let t: string = s.toLowerCase().trim();
  t = t.replace(/[.,!?;:'"“”‘’()\[\]{}—–\-]/g, ' ');
  t = t.replace(/\s+/g, ' ');
  return t.trim();
}

@Component
export struct EssayView {
  @State items: EssayItem[] = [];
  @State week: number = 0;
  @State idx: number = 0;
  @State mode: string = 'dictate'; // dictate | recite
  @State input: string = '';
  @State checked: boolean = false;
  @State passed: boolean = false;
  @State loading: boolean = true;
  @State err: string = '';
  @State busy: boolean = false;
  @State finished: boolean = false;
  @State passCount: number = 0;

  aboutToAppear(): void {
    this.load();
  }

  private async load(wantWeek: number = 0): Promise<void> {
    this.loading = true;
    this.err = '';
    this.idx = 0;
    this.input = '';
    this.checked = false;
    this.passed = false;
    this.finished = false;
    this.passCount = 0;
    try {
      const r = await apiEssay(wantWeek);
      this.week = r.week;
      this.items = r.items;
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  private async submit(): Promise<void> {
    if (this.busy || this.idx >= this.items.length) {
      return;
    }
    if (this.mode === 'dictate' && this.checked) {
      return;
    }
    const cur: EssayItem = this.items[this.idx];
    const ok: boolean = this.mode === 'recite' ? this.passed : normEn(this.input) === normEn(cur.en);
    this.passed = ok;
    this.checked = true;
    this.busy = true;
    try {
      await apiGradeEssay(cur.id, ok);
      if (ok) {
        this.passCount++;
      }
    } catch (e) {
      this.err = '记录失败：' + errMsg(e as Object);
    }
    this.busy = false;
  }

  private next(): void {
    this.idx++;
    this.input = '';
    this.checked = false;
    this.passed = false;
    if (this.idx >= this.items.length) {
      this.finished = true;
    }
  }

  private retry(): void {
    this.checked = false;
    this.passed = false;
    this.input = '';
  }

  build() {
    Column() {
      Row() {
        Column() {
          Text('每周作文模板句').fontSize(26).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
          Text('看中文默写英文 · 逐句过关' + (this.week > 0 ? ' · 第 ' + this.week + ' 周' : ''))
            .fontSize(13).fontColor(C_SUB).margin({ top: 4 })
        }.alignItems(HorizontalAlign.Start).layoutWeight(1)

        Row({ space: 8 }) {
          Text('默写').fontSize(13).fontColor(this.mode === 'dictate' ? C_PRIMARY : C_SUB)
            .backgroundColor(this.mode === 'dictate' ? C_PRIMARY_BG : C_CHIP)
            .padding({ left: 14, right: 14, top: 7, bottom: 7 }).borderRadius(14)
            .onClick(() => {
              this.mode = 'dictate';
              this.checked = false;
              this.input = '';
            })
          Text('背诵').fontSize(13).fontColor(this.mode === 'recite' ? C_PRIMARY : C_SUB)
            .backgroundColor(this.mode === 'recite' ? C_PRIMARY_BG : C_CHIP)
            .padding({ left: 14, right: 14, top: 7, bottom: 7 }).borderRadius(14)
            .onClick(() => {
              this.mode = 'recite';
              this.checked = false;
              this.input = '';
            })
          Button('上周').buttonStyle(ButtonStyleMode.NORMAL).height(32).fontSize(12)
            .enabled(this.week > 1)
            .onClick(() => {
              this.load(this.week > 1 ? this.week - 1 : 1);
            })
          Button('下周').buttonStyle(ButtonStyleMode.NORMAL).height(32).fontSize(12)
            .onClick(() => {
              this.load(this.week + 1);
            })
        }
      }.width('100%').margin({ bottom: 18 })

      if (this.loading) {
        Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 40 })
      } else if (this.err.length > 0 && this.items.length === 0) {
        Column() {
          Text('加载失败：' + this.err).fontSize(14).fontColor(C_RED)
          Button('重试').margin({ top: 12 }).onClick(() => {
            this.load();
          })
        }.margin({ top: 30 })
      } else if (this.items.length === 0) {
        Column() {
          Text('还没有录入模板句').fontSize(19).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
          Text('把每周模板句写入 essays 表（或让我帮你加一个导入接口）后，这里就出现默写队列。')
            .fontSize(14).fontColor(C_SUB).margin({ top: 10 }).textAlign(TextAlign.Center)
        }
        .padding(40).backgroundColor(C_CARD).borderRadius(16).margin({ top: 20 }).width('100%')
      } else if (this.finished) {
        Column() {
          Text('本周模板句过关完成').fontSize(24).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
          Text('共 ' + this.items.length + ' 句，过关 ' + this.passCount + ' 句').fontSize(15).fontColor(C_SUB)
            .margin({ top: 10 })
          Button('再来一遍').height(46).width(200).fontSize(16).backgroundColor(C_PRIMARY).margin({ top: 22 })
            .onClick(() => {
              this.load();
            })
        }
        .padding(40).backgroundColor(C_CARD).borderRadius(16).margin({ top: 20 }).width('100%')
      } else {
        Column() {
          Row() {
            Text('第 ' + (this.idx + 1) + ' / ' + this.items.length + ' 句').fontSize(13).fontColor(C_SUB)
            Blank()
            Text(this.mode === 'dictate' ? '默写模式' : '背诵模式').fontSize(12).fontColor(C_PRIMARY)
              .backgroundColor(C_PRIMARY_BG).padding({ left: 10, right: 10, top: 3, bottom: 3 }).borderRadius(10)
          }.width('100%')

          Column() {
            Text('中文').fontSize(12).fontColor(C_SUB)
            Text(this.items[this.idx].zh).fontSize(22).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
              .lineHeight(34).margin({ top: 6 })
          }
          .alignItems(HorizontalAlign.Start)
          .width('100%')
          .padding({ top: 18, bottom: 18 })

          if (this.mode === 'dictate') {
            TextArea({ text: this.input, placeholder: '在这里默写英文……' })
              .height(120)
              .fontSize(18)
              .enabled(!this.checked)
              .onChange((v: string) => {
                this.input = v;
              })
            if (this.checked) {
              Column() {
                Text(this.passed ? '✓ 默写正确' : '✗ 和标准答案有出入')
                  .fontSize(16).fontWeight(FontWeight.Medium).fontColor(this.passed ? C_GREEN : C_RED)
                Text('标准答案').fontSize(12).fontColor(C_SUB).margin({ top: 12 })
                Text(this.items[this.idx].en).fontSize(18).fontColor(C_TEXT).lineHeight(28).margin({ top: 4 })
              }
              .alignItems(HorizontalAlign.Start)
              .width('100%')
              .padding(16)
              .margin({ top: 12 })
              .backgroundColor(this.passed ? C_GREEN_BG : C_RED_BG)
              .borderRadius(12)
            }
            Row({ space: 12 }) {
              if (!this.checked) {
                Button('提交默写').height(46).layoutWeight(1).fontSize(16).backgroundColor(C_PRIMARY).onClick(() => {
                  this.submit();
                })
              } else {
                Button('再写一遍').height(46).layoutWeight(1).fontSize(16).buttonStyle(ButtonStyleMode.NORMAL)
                  .onClick(() => {
                    this.retry();
                  })
                Button('下一句').height(46).layoutWeight(1).fontSize(16).backgroundColor(C_PRIMARY).onClick(() => {
                  this.next();
                })
              }
            }.width('100%').margin({ top: 16 })
          } else {
            if (!this.checked) {
              Button('心里默背完，核对英文').height(48).width(280).fontSize(16).backgroundColor(C_PRIMARY)
                .margin({ top: 6 })
                .onClick(() => {
                  this.checked = true;
                })
            } else {
              Column() {
                Text('英文').fontSize(12).fontColor(C_SUB)
                Text(this.items[this.idx].en).fontSize(19).fontColor(C_TEXT).lineHeight(29).margin({ top: 4 })
              }
              .alignItems(HorizontalAlign.Start)
              .width('100%')
              .padding(16)
              .backgroundColor(C_PRIMARY_BG)
              .borderRadius(12)

              Row({ space: 12 }) {
                Button('没背对').height(46).layoutWeight(1).fontSize(16).fontColor(C_RED).backgroundColor(C_RED_BG)
                  .onClick(() => {
                    this.passed = false;
                    this.submit();
                  })
                Button('背对了').height(46).layoutWeight(1).fontSize(16).fontColor(C_GREEN).backgroundColor(C_GREEN_BG)
                  .onClick(() => {
                    this.passed = true;
                    this.submit();
                  })
              }.width('100%').margin({ top: 16 })
            }
            if (this.checked && this.busy) {
              Text('记录中…').fontSize(13).fontColor(C_SUB).margin({ top: 10 })
            }
            if (this.checked && !this.busy) {
              Button('下一句').height(46).width(200).fontSize(16).backgroundColor(C_PRIMARY).margin({ top: 12 })
                .onClick(() => {
                  this.next();
                })
            }
          }
        }
        .width('100%')
        .padding(28)
        .backgroundColor(C_CARD)
        .borderRadius(20)
        .constraintSize({ maxWidth: 820 })
      }
    }
    .width('100%')
    .height('100%')
    .padding({ left: 28, right: 28, top: 24, bottom: 24 })
    .backgroundColor(C_BG)
    .alignItems(HorizontalAlign.Center)
  }
}
