import { apiGradeWord, apiWords, errMsg, WordItem } from '../common/Api';
import {
  C_BG, C_CARD, C_CHIP, C_GREEN, C_GREEN_BG, C_LINE, C_ORANGE, C_ORANGE_BG, C_PRIMARY, C_PRIMARY_BG, C_RED,
  C_RED_BG, C_SUB, C_TEXT
} from '../common/Theme';

@Component
export struct WordsView {
  @State items: WordItem[] = [];
  @State idx: number = 0;
  @State revealed: boolean = false;
  @State loading: boolean = true;
  @State err: string = '';
  @State busy: boolean = false;
  @State finished: boolean = false;
  @State knownCount: number = 0;

  aboutToAppear(): void {
    this.load();
  }

  private async load(): Promise<void> {
    this.loading = true;
    this.err = '';
    this.idx = 0;
    this.revealed = false;
    this.finished = false;
    this.knownCount = 0;
    try {
      const r = await apiWords(30);
      this.items = r.items;
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  private async grade(g: string): Promise<void> {
    if (this.busy || this.idx >= this.items.length) {
      return;
    }
    this.busy = true;
    const cur: WordItem = this.items[this.idx];
    try {
      await apiGradeWord(cur.id, g);
      if (g === 'know') {
        this.knownCount++;
      }
      this.idx++;
      this.revealed = false;
      if (this.idx >= this.items.length) {
        this.finished = true;
      }
    } catch (e) {
      this.err = '提交失败：' + errMsg(e as Object);
    }
    this.busy = false;
  }

  @Builder
  gradeBtn(label: string, hint: string, bg: string, fg: string, g: string) {
    Column() {
      Button(label)
        .height(46)
        .fontSize(17)
        .fontColor(fg)
        .backgroundColor(bg)
        .width('100%')
        .onClick(() => {
          this.grade(g);
        })
      Text(hint).fontSize(11).fontColor(C_SUB).margin({ top: 5 })
    }.layoutWeight(1)
  }

  build() {
    Column() {
      Row() {
        Column() {
          Text('英语单词').fontSize(26).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
          Text('看英文 → 先想中文意思 → 再翻面确认').fontSize(13).fontColor(C_SUB).margin({ top: 4 })
        }.alignItems(HorizontalAlign.Start).layoutWeight(1)
        Button('刷新队列').buttonStyle(ButtonStyleMode.NORMAL).height(36).fontSize(14).onClick(() => {
          this.load();
        })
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
          Text('词库里还没有单词').fontSize(19).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
          Text('把词表导入家服后端（/api/words/import）后，这里就会出现每日学习队列。')
            .fontSize(14).fontColor(C_SUB).margin({ top: 10 }).textAlign(TextAlign.Center)
        }
        .padding(40).backgroundColor(C_CARD).borderRadius(16).margin({ top: 20 })
      } else if (this.finished) {
        Column() {
          Text('这一轮背完了').fontSize(24).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
          Text('共 ' + this.items.length + ' 个词，认识 ' + this.knownCount + ' 个').fontSize(15).fontColor(C_SUB)
            .margin({ top: 10 })
          Button('再来一组').height(46).width(200).fontSize(16).backgroundColor(C_PRIMARY).margin({ top: 22 })
            .onClick(() => {
              this.load();
            })
        }
        .padding(40).backgroundColor(C_CARD).borderRadius(16).margin({ top: 20 }).width('100%')
      } else {
        Column() {
          Row() {
            Text('第 ' + (this.idx + 1) + ' / ' + this.items.length + ' 个').fontSize(13).fontColor(C_SUB)
            Blank()
            if (this.items[this.idx].is_core === 1) {
              Text('核心词').fontSize(12).fontColor(C_PRIMARY).backgroundColor(C_PRIMARY_BG)
                .padding({ left: 10, right: 10, top: 3, bottom: 3 }).borderRadius(10)
            } else {
              Text('考研词').fontSize(12).fontColor(C_SUB).backgroundColor(C_CHIP)
                .padding({ left: 10, right: 10, top: 3, bottom: 3 }).borderRadius(10)
            }
          }.width('100%')

          Column() {
            Text(this.items[this.idx].word).fontSize(54).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
              .textAlign(TextAlign.Center)
            if (this.items[this.idx].phonetic.length > 0) {
              Text(this.items[this.idx].phonetic).fontSize(19).fontColor(C_SUB).margin({ top: 10 })
            }
          }
          .width('100%')
          .padding({ top: 46, bottom: 40 })

          if (!this.revealed) {
            Button('想好了，翻面看释义')
              .height(50)
              .width(280)
              .fontSize(17)
              .backgroundColor(C_PRIMARY)
              .onClick(() => {
                this.revealed = true;
              })
          } else {
            Divider().color(C_LINE)
            Column() {
              if (this.items[this.idx].meaning_short.length > 0) {
                Text(this.items[this.idx].meaning_short).fontSize(24).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
                  .textAlign(TextAlign.Center)
              }
              if (this.items[this.idx].meaning.length > 0) {
                Text(this.items[this.idx].meaning).fontSize(16).fontColor('#374151').lineHeight(25)
                  .textAlign(TextAlign.Center).margin({ top: 12 })
              }
            }
            .width('100%')
            .padding({ top: 22, bottom: 24 })

            Row({ space: 12 }) {
              this.gradeBtn('不认识', '重新排进短间隔', C_RED_BG, C_RED, 'unknown')
              this.gradeBtn('模糊', '下次更早再见', C_ORANGE_BG, C_ORANGE, 'fuzzy')
              this.gradeBtn('认识', '拉长复习间隔', C_GREEN_BG, C_GREEN, 'know')
            }.width('100%')
          }
        }
        .width('100%')
        .padding(28)
        .backgroundColor(C_CARD)
        .borderRadius(20)
        .constraintSize({ maxWidth: 760 })
      }
    }
    .width('100%')
    .height('100%')
    .padding({ left: 28, right: 28, top: 24, bottom: 24 })
    .backgroundColor(C_BG)
    .alignItems(HorizontalAlign.Center)
  }
}
