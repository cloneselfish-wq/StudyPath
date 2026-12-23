import {
  apiQuestion, apiSetFav, apiSetProgress, errMsg, QuestionDetail
} from '../common/Api';
import {
  C_BG, C_CARD, C_CHIP, C_GREEN, C_GREEN_BG, C_LINE, C_ORANGE, C_ORANGE_BG, C_PRIMARY, C_PRIMARY_BG,
  C_RED, C_RED_BG, C_SUB, C_TEXT
} from '../common/Theme';
import { MathView, PlainView } from '../components/MathView';
import { PageViewer } from './PageViewer';

@Component
export struct QuestionDetailView {
  @Prop qid: string = '';
  onBack: () => void = () => {
  };
  onChanged: () => void = () => {
  };
  @State d: QuestionDetail | null = null;
  @State loading: boolean = true;
  @State err: string = '';
  @State reveal: boolean = false;
  @State busy: boolean = false;
  @State viewerOpen: boolean = false;
  @State viewerTag: string = '';
  @State viewerTitle: string = '';
  @State viewerAlts: string[] = [];

  aboutToAppear(): void {
    this.load();
  }

  private async load(): Promise<void> {
    this.loading = true;
    this.err = '';
    this.reveal = false;
    try {
      const q: QuestionDetail = await apiQuestion(this.qid);
      this.d = q;
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  private async mark(status: string): Promise<void> {
    if (this.busy || this.d === null) {
      return;
    }
    this.busy = true;
    try {
      await apiSetProgress(this.qid, status);
      const cur: QuestionDetail = this.d as QuestionDetail;
      cur.status = status === 'none' ? 'none' : status;
      this.d = cur;
      this.onChanged();
    } catch (e) {
      this.err = '标记失败：' + errMsg(e as Object);
    }
    this.busy = false;
  }

  private async toggleFav(): Promise<void> {
    if (this.busy || this.d === null) {
      return;
    }
    this.busy = true;
    try {
      const cur: QuestionDetail = this.d as QuestionDetail;
      const next: boolean = !cur.fav;
      await apiSetFav(this.qid, next);
      cur.fav = next;
      this.d = cur;
      this.onChanged();
    } catch (e) {
      this.err = '收藏失败：' + errMsg(e as Object);
    }
    this.busy = false;
  }

  private openPage(tag: string, title: string): void {
    const cur: QuestionDetail = this.d as QuestionDetail;
    const alts: string[] = [];
    if (cur.page_tag.length > 0) {
      alts.push(cur.page_tag);
    }
    if (cur.answer_page_tag.length > 0 && cur.answer_page_tag !== cur.page_tag) {
      alts.push(cur.answer_page_tag);
    }
    this.viewerAlts = alts;
    this.viewerTag = tag;
    this.viewerTitle = title;
    this.viewerOpen = true;
  }

  @Builder
  chip(label: string, bg: string, fg: string) {
    Text(label)
      .fontSize(12)
      .fontColor(fg)
      .backgroundColor(bg)
      .padding({ left: 10, right: 10, top: 4, bottom: 4 })
      .borderRadius(10)
  }

  @Builder
  actionBtn(label: string, active: boolean, activeBg: string, activeFg: string, onTap: () => void) {
    Button(label)
      .buttonStyle(ButtonStyleMode.NORMAL)
      .height(40)
      .fontSize(14)
      .fontColor(active ? activeFg : C_TEXT)
      .backgroundColor(active ? activeBg : C_CHIP)
      .borderRadius(12)
      .onClick(() => {
        onTap();
      })
  }

  @Builder
  stemBlock(q: QuestionDetail) {
    Column() {
      Row({ space: 8 }) {
        this.chip(q.qtype.length > 0 ? q.qtype : '题目', C_PRIMARY_BG, C_PRIMARY)
        Text(q.chapter + (q.section_title.length > 0 ? ' · ' + q.section_title : ''))
          .fontSize(13).fontColor(C_SUB).layoutWeight(1).maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
        if (q.status === 'done') {
          this.chip('已会', C_GREEN_BG, C_GREEN)
        } else if (q.status === 'uncertain') {
          this.chip('模糊', C_ORANGE_BG, C_ORANGE)
        } else if (q.status === 'wrong') {
          this.chip('错题', C_RED_BG, C_RED)
        }
      }.width('100%').margin({ bottom: 10 })

      MathView({ text: q.stem, fontSize: 18 })
    }
    .alignItems(HorizontalAlign.Start)
    .width('100%')
    .padding(22)
    .backgroundColor(C_CARD)
    .borderRadius(16)
  }

  @Builder
  answerBlock(q: QuestionDetail) {
    Column() {
      Row() {
        Text('答案与解析').fontSize(17).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
        Blank()
        if (q.has_answer) {
          Button(this.reveal ? '遮住答案' : '显示答案')
            .buttonStyle(ButtonStyleMode.NORMAL)
            .height(34)
            .fontSize(13)
            .fontColor(C_PRIMARY)
            .backgroundColor(C_PRIMARY_BG)
            .onClick(() => {
              this.reveal = !this.reveal;
            })
        }
      }.width('100%')

      if (!q.has_answer) {
        Text('这题暂时没有解析（原书此处缺失或未识别），可以点“看原页”对照。')
          .fontSize(14).fontColor(C_SUB).margin({ top: 14 })
      } else if (!this.reveal) {
        Column() {
          Text('先自己在草稿纸上做一遍，再点开答案').fontSize(15).fontColor(C_SUB)
          Button('显示答案与解析')
            .height(42)
            .fontSize(15)
            .backgroundColor(C_PRIMARY)
            .margin({ top: 14 })
            .onClick(() => {
              this.reveal = true;
            })
        }
        .width('100%')
        .padding({ top: 26, bottom: 26 })
        .margin({ top: 12 })
        .backgroundColor('#fafbfd')
        .borderRadius(12)
      } else {
        Column() {
          Text('答案').fontSize(13).fontColor(C_SUB)
          if (q.answer_short.length > 0) {
            MathView({ text: q.answer_short, fontSize: 17 })
          } else {
            Text('（见解析）').fontSize(14).fontColor(C_SUB)
          }
          Divider().color(C_LINE).margin({ top: 10, bottom: 10 })
          Text('解析').fontSize(13).fontColor(C_SUB).margin({ bottom: 4 })
          if (q.analysis.length > 0) {
            MathView({ text: q.analysis, fontSize: 16 })
          } else {
            Text('（暂无文字解析）').fontSize(14).fontColor(C_SUB)
          }
        }
        .alignItems(HorizontalAlign.Start)
        .width('100%')
        .margin({ top: 12 })
      }
    }
    .alignItems(HorizontalAlign.Start)
    .width('100%')
    .padding(22)
    .backgroundColor(C_CARD)
    .borderRadius(16)
  }

  @Builder
  detailBody(q: QuestionDetail) {
    Column() {
      // 顶部栏
      Row({ space: 10 }) {
        Button('← 返回').buttonStyle(ButtonStyleMode.NORMAL).height(36).fontSize(14).onClick(() => {
          this.onBack();
        })
        Text(q.book + ' · 第 ' + q.qnum + ' 题').fontSize(16).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
          .layoutWeight(1).maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
        if (q.page_tag.length > 0) {
          Button('看原页').buttonStyle(ButtonStyleMode.NORMAL).height(36).fontSize(13).onClick(() => {
            this.openPage(q.page_tag, '题目原页');
          })
        }
        if (q.answer_page_tag.length > 0) {
          Button('答案页').buttonStyle(ButtonStyleMode.NORMAL).height(36).fontSize(13).onClick(() => {
            this.openPage(q.answer_page_tag, '答案原页');
          })
        }
      }.width('100%').margin({ bottom: 14 })

      Row({ space: 14 }) {
        // 左栏：题目 + 标记
        Column({ space: 14 }) {
          this.stemBlock(q)
          Row({ space: 10 }) {
            this.actionBtn('会了', q.status === 'done', C_GREEN_BG, C_GREEN, () => {
              this.mark(q.status === 'done' ? 'none' : 'done');
            })
            this.actionBtn('模糊', q.status === 'uncertain', C_ORANGE_BG, C_ORANGE, () => {
              this.mark(q.status === 'uncertain' ? 'none' : 'uncertain');
            })
            this.actionBtn('错题', q.status === 'wrong', C_RED_BG, C_RED, () => {
              this.mark(q.status === 'wrong' ? 'none' : 'wrong');
            })
            Blank()
            this.actionBtn(q.fav ? '★ 已收藏' : '☆ 收藏', q.fav, '#fff4d6', '#b45309', () => {
              this.toggleFav();
            })
          }.width('100%')
        }.layoutWeight(5).alignItems(HorizontalAlign.Start)

        // 右栏：答案与解析
        Column() {
          this.answerBlock(q)
        }.layoutWeight(6).alignItems(HorizontalAlign.Start)
      }
      .width('100%')
      .alignItems(VerticalAlign.Top)
    }
    .width('100%')
  }

  build() {
    Stack() {
      Scroll() {
        Column() {
          if (this.loading) {
            Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 60 })
          } else if (this.err.length > 0) {
            Column() {
              Text('加载失败：' + this.err).fontSize(14).fontColor(C_RED)
              Button('重试').margin({ top: 12 }).onClick(() => {
                this.load();
              })
            }.margin({ top: 60 })
          } else if (this.d !== null) {
            this.detailBody(this.d as QuestionDetail)
          }
        }
        .width('100%')
        .padding({ left: 24, right: 24, top: 20, bottom: 30 })
        .constraintSize({ maxWidth: 1500 })
      }
      .width('100%')
      .height('100%')
      .align(Alignment.Top)
      .backgroundColor(C_BG)

      if (this.viewerOpen) {
        Column() {
          PageViewer({
            tag: this.viewerTag,
            title: this.viewerTitle,
            altTags: this.viewerAlts,
            onClose: () => {
              this.viewerOpen = false;
            },
            onSwitch: (t: string) => {
              this.viewerTag = t;
              this.viewerTitle = t.indexOf('_a_') > 0 ? '答案原页' : '题目原页';
            }
          })
        }
        .width('100%')
        .height('100%')
      }
    }
    .width('100%')
    .height('100%')
  }
}
