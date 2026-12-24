import {
  apiBooks, apiQuestions, BookInfo, errMsg, GroupInfo, QItem
} from '../common/Api';
import {
  C_BG, C_CARD, C_CHIP, C_GREEN, C_GREEN_BG, C_LINE, C_PRIMARY, C_PRIMARY_BG, C_RED, C_RED_BG, C_SUB, C_TEXT
} from '../common/Theme';
import { QuestionDetailView } from './QuestionDetailView';

const PAGE_SIZE: number = 100;

@Component
export struct BooksView {
  @Prop subject: string = '数学一';
  @Prop initialQid: string = '';
  @Prop embedded: boolean = false;
  @State level: number = 0; // 0 书列表 1 章节列表 2 题列表
  @State books: BookInfo[] = [];
  @State loading: boolean = true;
  @State err: string = '';
  @State selBook: string = '';
  @State selChapter: string = '';
  @State selSection: string = '';
  @State selName: string = '';
  @State filter: string = '';
  @State qtype: string = '';
  @State qlist: QItem[] = [];
  @State qtotal: number = 0;
  @State qLoading: boolean = false;
  @State detailQid: string = '';

  aboutToAppear(): void {
    this.loadBooks();
    if (this.initialQid.length > 0) {
      this.detailQid = this.initialQid;
    }
  }

  private async loadBooks(): Promise<void> {
    this.loading = true;
    this.err = '';
    try {
      const r = await apiBooks();
      this.books = r.books.filter((b: BookInfo): boolean => b.subject === this.subject);
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  private bookOf(code: string): BookInfo | null {
    for (let i = 0; i < this.books.length; i++) {
      if (this.books[i].code === code) {
        return this.books[i];
      }
    }
    return null;
  }

  private currentQtypes(): string[] {
    const b: BookInfo | null = this.bookOf(this.selBook);
    return b !== null ? b.qtypes : [];
  }

  private async loadQuestions(): Promise<void> {
    this.qLoading = true;
    this.err = '';
    try {
      const r = await apiQuestions(this.selBook, this.selChapter, this.selSection, this.filter, this.qtype,
        PAGE_SIZE, 0);
      this.qlist = r.items;
      this.qtotal = r.total;
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.qLoading = false;
  }

  private openBook(b: BookInfo): void {
    this.selBook = b.code;
    this.level = 1;
  }

  private openGroup(g: GroupInfo): void {
    this.selChapter = g.chapter;
    this.selSection = g.section;
    this.selName = g.name;
    this.filter = '';
    this.qtype = '';
    this.level = 2;
    this.loadQuestions();
  }

  @Builder
  bookCard(b: BookInfo) {
    Column() {
      Row() {
        Column() {
          Text(b.title).fontSize(18).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
          Text('共 ' + b.total + ' 题 · 已做 ' + b.done + ' 题').fontSize(13).fontColor(C_SUB).margin({ top: 4 })
        }.alignItems(HorizontalAlign.Start).layoutWeight(1)
        Text('进入 →').fontSize(14).fontColor(C_PRIMARY)
      }.width('100%')

      Progress({ value: b.done, total: b.total > 0 ? b.total : 1, type: ProgressType.Linear })
        .width('100%')
        .color(C_PRIMARY)
        .backgroundColor('#e9edf5')
        .margin({ top: 14 })
    }
    .width('100%')
    .padding(22)
    .backgroundColor(C_CARD)
    .borderRadius(16)
    .onClick(() => {
      this.openBook(b);
    })
  }

  @Builder
  groupRow(g: GroupInfo) {
    Row() {
      Column() {
        Text(g.name.length > 0 ? g.name : g.chapter).fontSize(16).fontColor(C_TEXT).maxLines(2)
          .textOverflow({ overflow: TextOverflow.Ellipsis })
        Text('共 ' + g.total + ' 题 · 已做 ' + g.done + ' · 错题 ' + g.wrong).fontSize(12).fontColor(C_SUB)
          .margin({ top: 4 })
      }.alignItems(HorizontalAlign.Start).layoutWeight(1)

      if (g.total > 0) {
        Text(Math.round(g.done * 100 / g.total) + '%').fontSize(13).fontColor(g.done >= g.total ? C_GREEN : C_PRIMARY)
          .margin({ right: 10 })
      }
      Text('→').fontSize(15).fontColor(C_SUB)
    }
    .width('100%')
    .padding({ left: 20, right: 20, top: 14, bottom: 14 })
    .backgroundColor(C_CARD)
    .onClick(() => {
      this.openGroup(g);
    })
  }

  @Builder
  filterChip(label: string, val: string, cur: string, onPick: (v: string) => void) {
    Text(label)
      .fontSize(13)
      .fontColor(cur === val ? C_PRIMARY : C_SUB)
      .backgroundColor(cur === val ? C_PRIMARY_BG : C_CHIP)
      .padding({ left: 14, right: 14, top: 7, bottom: 7 })
      .borderRadius(14)
      .margin({ right: 8 })
      .onClick(() => {
        onPick(val);
      })
  }

  @Builder
  qRow(q: QItem) {
    Row() {
      Column() {
        Row({ space: 6 }) {
          Text('' + q.qnum).fontSize(14).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
          Text(q.qtype).fontSize(11).fontColor(C_PRIMARY).backgroundColor(C_PRIMARY_BG)
            .padding({ left: 6, right: 6, top: 1, bottom: 1 }).borderRadius(6)
          if (q.status === 'done') {
            Text('已会').fontSize(11).fontColor(C_GREEN).backgroundColor(C_GREEN_BG)
              .padding({ left: 6, right: 6, top: 1, bottom: 1 }).borderRadius(6)
          } else if (q.status === 'uncertain') {
            Text('模糊').fontSize(11).fontColor('#c2660a').backgroundColor('#fef3e2')
              .padding({ left: 6, right: 6, top: 1, bottom: 1 }).borderRadius(6)
          } else if (q.status === 'wrong') {
            Text('错题').fontSize(11).fontColor(C_RED).backgroundColor(C_RED_BG)
              .padding({ left: 6, right: 6, top: 1, bottom: 1 }).borderRadius(6)
          }
          if (q.fav) {
            Text('★').fontSize(12).fontColor('#d97706')
          }
        }

        Text(q.preview.replace(/\n/g, ' ')).fontSize(14).fontColor('#374151').margin({ top: 5 }).maxLines(2)
          .textOverflow({ overflow: TextOverflow.Ellipsis })
      }.alignItems(HorizontalAlign.Start).layoutWeight(1)

      Text('→').fontSize(15).fontColor(C_SUB).margin({ left: 10 })
    }
    .width('100%')
    .padding({ left: 20, right: 20, top: 14, bottom: 14 })
    .backgroundColor(C_CARD)
    .onClick(() => {
      this.detailQid = q.id;
    })
  }

  @Builder
  header(title: string, showBack: boolean) {
    Row({ space: 10 }) {
      if (showBack) {
        Button('← 返回').buttonStyle(ButtonStyleMode.NORMAL).height(36).fontSize(14).onClick(() => {
          if (this.level === 2) {
            this.level = 1;
          } else if (this.level === 1) {
            this.level = 0;
            this.loadBooks();
          }
        })
      }
      Text(title).fontSize(24).fontWeight(FontWeight.Bold).fontColor(C_TEXT).layoutWeight(1)
        .maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
    }.width('100%').margin({ bottom: 16 })
  }

  build() {
    Stack() {
      if (this.detailQid.length > 0) {
        QuestionDetailView({
          qid: this.detailQid,
          onBack: () => {
            this.detailQid = '';
            if (this.level === 2) {
              this.loadQuestions();
            }
          }
        })
      } else if (this.level === 0) {
        Scroll() {
          Column() {
            if (!this.embedded) {
              this.header(this.subject, false)
            }
            if (this.loading) {
              Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 40 })
            } else if (this.err.length > 0) {
              Column() {
                Text('加载失败：' + this.err).fontSize(14).fontColor(C_RED)
                Button('重试').margin({ top: 12 }).onClick(() => {
                  this.loadBooks();
                })
              }.margin({ top: 30 })
            } else {
              Column({ space: 12 }) {
                ForEach(this.books, (b: BookInfo) => {
                  this.bookCard(b)
                }, (b: BookInfo) => b.code)
              }.width('100%')
            }
          }
          .width('100%')
          .padding({ left: 28, right: 28, top: this.embedded ? 8 : 24, bottom: 24 })
          .constraintSize({ maxWidth: 1300 })
        }
        .width('100%').height('100%').align(Alignment.Top).backgroundColor(C_BG)
      } else if (this.level === 1) {
        Scroll() {
          Column() {
            this.header(this.bookOf(this.selBook) !== null ? (this.bookOf(this.selBook) as BookInfo).title : '', true)
            Column() {
              ForEach(this.bookOf(this.selBook) !== null ?
                ((this.bookOf(this.selBook) as BookInfo).groups.filter((g: GroupInfo): boolean => g.total > 0)) : [],
                (g: GroupInfo, idx: number) => {
                  Column() {
                    this.groupRow(g)
                    if (idx < ((this.bookOf(this.selBook) as BookInfo).groups.filter((x: GroupInfo): boolean => x.total > 0).length) - 1) {
                      Divider().color(C_LINE).margin({ left: 20, right: 20 })
                    }
                  }
                }, (g: GroupInfo, idx: number) => g.chapter + '|' + g.section + '|' + idx)
            }
            .width('100%')
            .backgroundColor(C_CARD)
            .borderRadius(16)
          }
          .width('100%')
          .padding({ left: 28, right: 28, top: this.embedded ? 8 : 24, bottom: 24 })
          .constraintSize({ maxWidth: 1300 })
        }
        .width('100%').height('100%').align(Alignment.Top).backgroundColor(C_BG)
      } else {
        Scroll() {
          Column() {
            this.header(this.selName, true)
            Row() {
              this.filterChip('全部', '', this.filter, (v: string) => {
                this.filter = v;
                this.loadQuestions();
              })
              this.filterChip('未做', 'todo', this.filter, (v: string) => {
                this.filter = v;
                this.loadQuestions();
              })
              this.filterChip('错题', 'wrong', this.filter, (v: string) => {
                this.filter = v;
                this.loadQuestions();
              })
              this.filterChip('收藏', 'fav', this.filter, (v: string) => {
                this.filter = v;
                this.loadQuestions();
              })
              ForEach(this.currentQtypes(), (qt: string) => {
                this.filterChip(qt, qt, this.qtype, (v: string) => {
                  this.qtype = this.qtype === v ? '' : v;
                  this.loadQuestions();
                })
              }, (qt: string) => qt)
              Blank()
              Text('共 ' + this.qtotal + ' 题').fontSize(13).fontColor(C_SUB)
            }.width('100%').margin({ bottom: 14 })

            if (this.qLoading) {
              Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 30 })
            } else if (this.err.length > 0) {
              Text('加载失败：' + this.err).fontSize(14).fontColor(C_RED).margin({ top: 20 })
            } else if (this.qlist.length === 0) {
              Text('这里暂时没有符合条件的题目').fontSize(15).fontColor(C_SUB).margin({ top: 30 })
            } else {
              Column() {
                ForEach(this.qlist, (q: QItem, idx: number) => {
                  Column() {
                    this.qRow(q)
                    if (idx < this.qlist.length - 1) {
                      Divider().color(C_LINE).margin({ left: 20, right: 20 })
                    }
                  }
                }, (q: QItem) => q.id + '|' + q.status + '|' + (q.fav ? '1' : '0'))
              }
              .width('100%')
              .backgroundColor(C_CARD)
              .borderRadius(16)
            }
          }
          .width('100%')
          .padding({ left: 28, right: 28, top: this.embedded ? 8 : 24, bottom: 24 })
          .constraintSize({ maxWidth: 1300 })
        }
        .width('100%').height('100%').align(Alignment.Top).backgroundColor(C_BG)
      }
    }
    .width('100%')
    .height('100%')
  }
}
