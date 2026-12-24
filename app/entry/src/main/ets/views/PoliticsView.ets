import {
  apiPoliticsCard, apiPoliticsCards, apiPoliticsCardsMeta, apiPoliticsList, apiPoliticsToday, errMsg,
  PoliticsCardCategory, PoliticsCardDetail, PoliticsCardItem, PoliticsCardSource, PoliticsPoint
} from '../common/Api';
import {
  C_BG, C_CARD, C_CHIP, C_LINE, C_PRIMARY, C_PRIMARY_BG, C_RED, C_SUB, C_TEXT
} from '../common/Theme';

@Component
export struct PoliticsView {
  // 顶部页签：cards = 背诵卡片（默认），daily = 每日知识点
  @State mode: string = 'cards';

  // ---- 每日知识点
  @State today: PoliticsPoint | null = null;
  @State list: PoliticsPoint[] = [];
  @State loading: boolean = true;
  @State err: string = '';

  // ---- 背诵卡片
  @State cats: PoliticsCardCategory[] = [];
  @State selCat: string = '';
  @State selSrc: string = '';
  @State keyword: string = '';
  @State cards: PoliticsCardItem[] = [];
  @State total: number = 0;
  @State cardsLoading: boolean = false;
  @State cardsErr: string = '';
  @State metaLoaded: boolean = false;

  // ---- 卡片详情
  @State detailId: number = 0;
  @State detail: PoliticsCardDetail | null = null;
  @State detailLoading: boolean = false;

  aboutToAppear(): void {
    this.loadDaily();
    this.loadMeta();
  }

  private async loadDaily(): Promise<void> {
    this.loading = true;
    this.err = '';
    try {
      this.today = await apiPoliticsToday();
      const r = await apiPoliticsList();
      this.list = r.items;
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  private async loadMeta(): Promise<void> {
    this.cardsErr = '';
    try {
      const m = await apiPoliticsCardsMeta();
      this.cats = m.categories;
      this.metaLoaded = true;
    } catch (e) {
      this.cardsErr = errMsg(e as Object);
      this.metaLoaded = true;
    }
    this.loadCards();
  }

  private async loadCards(): Promise<void> {
    this.cardsLoading = true;
    this.cardsErr = '';
    try {
      const r = await apiPoliticsCards(this.selCat, this.selSrc, this.keyword.trim(), 300, 0);
      this.cards = r.items;
      this.total = r.total;
    } catch (e) {
      this.cardsErr = errMsg(e as Object);
    }
    this.cardsLoading = false;
  }

  private currentSources(): PoliticsCardSource[] {
    for (let i = 0; i < this.cats.length; i++) {
      if (this.cats[i].category === this.selCat) {
        return this.cats[i].sources;
      }
    }
    return [];
  }

  private pickCat(c: string): void {
    this.selCat = c;
    this.selSrc = '';
    this.loadCards();
  }

  private pickSrc(s: string): void {
    this.selSrc = this.selSrc === s ? '' : s;
    this.loadCards();
  }

  private async openCard(id: number): Promise<void> {
    this.detailId = id;
    this.detail = null;
    this.detailLoading = true;
    this.cardsErr = '';
    try {
      this.detail = await apiPoliticsCard(id);
    } catch (e) {
      this.cardsErr = errMsg(e as Object);
    }
    this.detailLoading = false;
  }

  private closeCard(): void {
    this.detailId = 0;
    this.detail = null;
  }

  // ------------------------------------------------------------------ builders
  @Builder
  seg(label: string, val: string) {
    Text(label)
      .fontSize(14)
      .fontColor(this.mode === val ? C_PRIMARY : C_SUB)
      .fontWeight(this.mode === val ? FontWeight.Medium : FontWeight.Normal)
      .backgroundColor(this.mode === val ? C_CARD : '#00000000')
      .padding({ left: 16, right: 16, top: 8, bottom: 8 })
      .borderRadius(12)
      .onClick(() => {
        this.mode = val;
      })
  }

  @Builder
  chip(label: string, active: boolean, onPick: () => void) {
    Text(label)
      .fontSize(13)
      .fontColor(active ? C_PRIMARY : C_SUB)
      .backgroundColor(active ? C_PRIMARY_BG : C_CHIP)
      .padding({ left: 14, right: 14, top: 7, bottom: 7 })
      .borderRadius(14)
      .margin({ right: 8, bottom: 8 })
      .onClick(() => {
        onPick();
      })
  }

  @Builder
  cardRow(c: PoliticsCardItem) {
    Column() {
      Row({ space: 6 }) {
        Text(c.category).fontSize(11).fontColor(C_PRIMARY).backgroundColor(C_PRIMARY_BG)
          .padding({ left: 6, right: 6, top: 1, bottom: 1 }).borderRadius(6)
        Text(c.title).fontSize(16).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
          .maxLines(2).textOverflow({ overflow: TextOverflow.Ellipsis }).layoutWeight(1)
      }.width('100%').alignItems(VerticalAlign.Top)

      Text(c.preview).fontSize(14).fontColor('#4b5563').margin({ top: 6 }).maxLines(2)
        .textOverflow({ overflow: TextOverflow.Ellipsis }).width('100%')

      Row() {
        Text(c.source).fontSize(12).fontColor(C_SUB).layoutWeight(1).maxLines(1)
          .textOverflow({ overflow: TextOverflow.Ellipsis })
        Text('p.' + c.page).fontSize(12).fontColor(C_SUB).margin({ left: 8 })
        Text('→').fontSize(15).fontColor(C_SUB).margin({ left: 8 })
      }.width('100%').margin({ top: 8 })
    }
    .width('100%')
    .padding({ left: 20, right: 20, top: 14, bottom: 14 })
    .alignItems(HorizontalAlign.Start)
    .onClick(() => {
      this.openCard(c.id);
    })
  }

  @Builder
  dailyPane() {
    if (this.loading) {
      Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 40 })
    } else if (this.err.length > 0) {
      Column() {
        Text('加载失败：' + this.err).fontSize(14).fontColor(C_RED)
        Button('重试').margin({ top: 12 }).onClick(() => {
          this.loadDaily();
        })
      }.margin({ top: 30 })
    } else {
      Row({ space: 14 }) {
        Column() {
          if (this.today !== null) {
            Text('今日知识点 · ' + this.today.date).fontSize(13).fontColor(C_PRIMARY)
            Text(this.today.title).fontSize(22).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
              .margin({ top: 10 })
            Text(this.today.content).fontSize(16).fontColor('#374151').lineHeight(28).margin({ top: 12 })
          } else {
            Text('还没有政治知识点').fontSize(16).fontColor(C_SUB)
          }
        }
        .alignItems(HorizontalAlign.Start)
        .layoutWeight(1)
        .padding(24)
        .backgroundColor(C_CARD)
        .borderRadius(16)

        Column() {
          Text('往期知识点').fontSize(16).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
            .margin({ bottom: 6 })
          if (this.list.length === 0) {
            Text('暂无').fontSize(14).fontColor(C_SUB).margin({ top: 10 })
          }
          ForEach(this.list, (p: PoliticsPoint, idx: number) => {
            Column() {
              Row() {
                Text(p.date).fontSize(13).fontColor(C_SUB).width(96)
                Text(p.title).fontSize(15).fontColor(C_TEXT).layoutWeight(1)
              }.width('100%').padding({ top: 10, bottom: 10 })
              if (idx < this.list.length - 1) {
                Divider().color(C_LINE)
              }
            }
          }, (p: PoliticsPoint) => p.date)
        }
        .alignItems(HorizontalAlign.Start)
        .width(360)
        .padding(22)
        .backgroundColor(C_CARD)
        .borderRadius(16)
      }.width('100%').alignItems(VerticalAlign.Top)
    }
  }

  @Builder
  cardsPane() {
    Column() {
      // 一级分类：全部 + 时政 / 大题模板 / 选必背 / 答题魔板
      Flex({ wrap: FlexWrap.Wrap }) {
        this.chip('全部 ' + (this.metaLoaded ? this.countAllLabel() : ''), this.selCat.length === 0, () => {
          this.pickCat('');
        })
        ForEach(this.cats, (c: PoliticsCardCategory) => {
          this.chip(c.category + ' ' + c.count, this.selCat === c.category, () => {
            this.pickCat(c.category);
          })
        }, (c: PoliticsCardCategory) => c.category)
      }.width('100%')

      // 二级筛选：某个分类下的来源
      if (this.selCat.length > 0) {
        Flex({ wrap: FlexWrap.Wrap }) {
          this.chip('全部来源', this.selSrc.length === 0, () => {
            this.pickSrc('');
          })
          ForEach(this.currentSources(), (s: PoliticsCardSource) => {
            this.chip(s.source + ' ' + s.count, this.selSrc === s.source, () => {
              this.pickSrc(s.source);
            })
          }, (s: PoliticsCardSource) => s.source)
        }.width('100%').margin({ top: 2 })
      }

      // 搜索框
      Row({ space: 8 }) {
        TextInput({ placeholder: '搜索标题或正文关键词', text: this.keyword })
          .layoutWeight(1)
          .height(40)
          .fontSize(14)
          .backgroundColor(C_CARD)
          .borderRadius(12)
          .onChange((v: string) => {
            const old: string = this.keyword;
            this.keyword = v;
            if (v.length === 0 && old.length > 0) {
              this.loadCards();
            }
          })
          .onSubmit(() => {
            this.loadCards();
          })
        Button('搜索')
          .height(40)
          .fontSize(14)
          .backgroundColor(C_PRIMARY)
          .onClick(() => {
            this.loadCards();
          })
        if (this.keyword.length > 0) {
          Button('清空')
            .height(40)
            .fontSize(14)
            .buttonStyle(ButtonStyleMode.NORMAL)
            .onClick(() => {
              this.keyword = '';
              this.loadCards();
            })
        }
      }.width('100%').margin({ top: 4, bottom: 12 })

      Row() {
        Text('共 ' + this.total + ' 张卡片').fontSize(13).fontColor(C_SUB)
      }.width('100%').margin({ bottom: 10 })

      if (this.cardsLoading) {
        Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 30 })
      } else if (this.cardsErr.length > 0) {
        Column() {
          Text('加载失败：' + this.cardsErr).fontSize(14).fontColor(C_RED)
          Button('重试').margin({ top: 12 }).onClick(() => {
            this.loadCards();
          })
        }.margin({ top: 24 })
      } else if (this.cards.length === 0) {
        Text('没有符合条件的卡片').fontSize(15).fontColor(C_SUB).margin({ top: 30 })
      } else {
        Column() {
          ForEach(this.cards, (c: PoliticsCardItem, idx: number) => {
            Column() {
              this.cardRow(c)
              if (idx < this.cards.length - 1) {
                Divider().color(C_LINE).margin({ left: 20, right: 20 })
              }
            }
          }, (c: PoliticsCardItem) => '' + c.id)
        }
        .width('100%')
        .backgroundColor(C_CARD)
        .borderRadius(16)
      }
    }.width('100%').alignItems(HorizontalAlign.Start)
  }

  private countAllLabel(): string {
    let n: number = 0;
    for (let i = 0; i < this.cats.length; i++) {
      n += this.cats[i].count;
    }
    return '' + n;
  }

  @Builder
  detailCard(d: PoliticsCardDetail) {
    Column() {
      Text(d.title).fontSize(22).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
      Text(d.source + ' · 第 ' + d.seq + ' 条 · 原书 p.' + d.page)
        .fontSize(12).fontColor(C_SUB).margin({ top: 8 })
      Divider().color(C_LINE).margin({ top: 14, bottom: 14 })
      Text(d.content)
        .fontSize(17)
        .fontColor('#1f2937')
        .lineHeight(31)
        .copyOption(CopyOptions.LocalDevice)
        .width('100%')
    }
    .width('100%')
    .alignItems(HorizontalAlign.Start)
    .padding(26)
    .backgroundColor(C_CARD)
    .borderRadius(16)
  }

  @Builder
  detailPane() {
    Scroll() {
      Column() {
        Row({ space: 10 }) {
          Button('← 返回').buttonStyle(ButtonStyleMode.NORMAL).height(36).fontSize(14).onClick(() => {
            this.closeCard();
          })
          if (this.detail !== null) {
            Text((this.detail as PoliticsCardDetail).category).fontSize(12).fontColor(C_PRIMARY)
              .backgroundColor(C_PRIMARY_BG).padding({ left: 8, right: 8, top: 3, bottom: 3 }).borderRadius(8)
          }
          Text('背诵卡片').fontSize(20).fontWeight(FontWeight.Bold).fontColor(C_TEXT).layoutWeight(1)
            .maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
        }.width('100%').margin({ bottom: 16 })

        if (this.detailLoading) {
          Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 40 })
        } else if (this.cardsErr.length > 0) {
          Column() {
            Text('加载失败：' + this.cardsErr).fontSize(14).fontColor(C_RED)
            Button('重试').margin({ top: 12 }).onClick(() => {
              this.openCard(this.detailId);
            })
          }.margin({ top: 24 })
        } else if (this.detail !== null) {
          this.detailCard(this.detail as PoliticsCardDetail)
          Row({ space: 12 }) {
            Button('← 上一张')
              .buttonStyle(ButtonStyleMode.NORMAL)
              .height(40)
              .fontSize(14)
              .enabled((this.detail as PoliticsCardDetail).prev !== null)
              .onClick(() => {
                const p = (this.detail as PoliticsCardDetail).prev;
                if (p !== null) {
                  this.openCard(p.id);
                }
              })
            Blank()
            Button('下一张 →')
              .buttonStyle(ButtonStyleMode.NORMAL)
              .height(40)
              .fontSize(14)
              .enabled((this.detail as PoliticsCardDetail).next !== null)
              .onClick(() => {
                const n = (this.detail as PoliticsCardDetail).next;
                if (n !== null) {
                  this.openCard(n.id);
                }
              })
          }.width('100%').margin({ top: 14 })
        }
      }
      .width('100%')
      .padding({ left: 28, right: 28, top: 24, bottom: 24 })
      .constraintSize({ maxWidth: 1100 })
    }
    .width('100%').height('100%').align(Alignment.Top).backgroundColor(C_BG)
  }

  build() {
    Stack() {
      if (this.detailId > 0) {
        this.detailPane()
      } else {
        Scroll() {
          Column() {
            Row({ space: 10 }) {
              Text('政治').fontSize(26).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
              Blank()
              Row() {
                this.seg('背诵卡片', 'cards')
                this.seg('每日知识点', 'daily')
              }
              .backgroundColor(C_CHIP)
              .padding(4)
              .borderRadius(16)
            }.width('100%')

            Text('2028 考研 · 2027 版资料整理：时政 / 大题模板 / 选必背 / 答题魔板')
              .fontSize(13).fontColor(C_SUB).margin({ top: 6, bottom: 18 })

            if (this.mode === 'daily') {
              this.dailyPane()
            } else {
              this.cardsPane()
            }
          }
          .width('100%')
          .padding({ left: 28, right: 28, top: 24, bottom: 24 })
          .constraintSize({ maxWidth: 1300 })
        }
        .width('100%').height('100%').align(Alignment.Top).backgroundColor(C_BG)
      }
    }.width('100%').height('100%')
  }
}
