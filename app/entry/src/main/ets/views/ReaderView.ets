import {
  apiReaderNode, apiReaderSearch, apiReaderSources, apiReaderToc, errMsg, ReaderNodeDetail,
  ReaderSearchItem, ReaderSource, ReaderTocItem
} from '../common/Api';
import {
  C_BG, C_CARD, C_CHIP, C_LINE, C_PRIMARY, C_PRIMARY_BG, C_RED, C_SUB, C_TEXT
} from '../common/Theme';

// 通用阅读库引擎：任何分层知识内容（核心考案考点 / 未来新资料）按 reader_sources + reader_nodes 入库即可阅读
@Component
export struct ReaderView {
  @Prop source: string = '';
  @Prop embedded: boolean = false;

  @State sourceTitle: string = '知识库';
  @State parents: number[] = [];
  @State parentTitles: string[] = [];
  @State items: ReaderTocItem[] = [];
  @State loading: boolean = true;
  @State err: string = '';
  @State keyword: string = '';
  @State searchItems: ReaderSearchItem[] = [];
  @State searched: boolean = false;
  @State detailId: number = 0;
  @State detail: ReaderNodeDetail | null = null;
  @State detailLoading: boolean = false;
  @State detailErr: string = '';

  aboutToAppear(): void {
    this.loadSourceTitle();
    this.loadToc(0);
  }

  private async loadSourceTitle(): Promise<void> {
    try {
      const r = await apiReaderSources();
      for (let i = 0; i < r.sources.length; i++) {
        const s: ReaderSource = r.sources[i];
        if (s.id === this.source) {
          this.sourceTitle = s.title;
        }
      }
    } catch (e) {
      // 标题失败不阻断正文
    }
  }

  private async loadToc(parent: number): Promise<void> {
    this.loading = true;
    this.err = '';
    this.searched = false;
    this.searchItems = [];
    try {
      const r = await apiReaderToc(this.source, parent);
      this.items = r.items;
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  private openDir(item: ReaderTocItem): void {
    const np: number[] = [];
    for (let i = 0; i < this.parents.length; i++) {
      np.push(this.parents[i]);
    }
    np.push(item.id);
    const nt: string[] = [];
    for (let i = 0; i < this.parentTitles.length; i++) {
      nt.push(this.parentTitles[i]);
    }
    nt.push(item.title);
    this.parents = np;
    this.parentTitles = nt;
    this.loadToc(item.id);
  }

  private backDir(): void {
    if (this.parents.length === 0) {
      return;
    }
    const np: number[] = [];
    const nt: string[] = [];
    for (let i = 0; i < this.parents.length - 1; i++) {
      np.push(this.parents[i]);
      nt.push(this.parentTitles[i]);
    }
    this.parents = np;
    this.parentTitles = nt;
    this.loadToc(np.length > 0 ? np[np.length - 1] : 0);
  }

  private async doSearch(): Promise<void> {
    const q: string = this.keyword.trim();
    if (q.length === 0) {
      this.searched = false;
      this.searchItems = [];
      return;
    }
    this.loading = true;
    this.err = '';
    try {
      const r = await apiReaderSearch(this.source, q);
      this.searchItems = r.items;
      this.searched = true;
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  private clearSearch(): void {
    this.keyword = '';
    this.searched = false;
    this.searchItems = [];
  }

  private async openNode(id: number): Promise<void> {
    this.detailId = id;
    this.detail = null;
    this.detailLoading = true;
    this.detailErr = '';
    try {
      this.detail = await apiReaderNode(id);
    } catch (e) {
      this.detailErr = errMsg(e as Object);
    }
    this.detailLoading = false;
  }

  @Builder
  tocRow(item: ReaderTocItem) {
    Row({ space: 10 }) {
      Text(item.title)
        .fontSize(15)
        .fontColor(C_TEXT)
        .layoutWeight(1)
        .maxLines(2)
        .textOverflow({ overflow: TextOverflow.Ellipsis })
      Text(item.leaf ? '→' : '›')
        .fontSize(15)
        .fontColor(item.leaf ? C_SUB : C_PRIMARY)
    }
    .width('100%')
    .padding({ left: 20, right: 20, top: 13, bottom: 13 })
    .onClick(() => {
      if (item.leaf) {
        this.openNode(item.id);
      } else {
        this.openDir(item);
      }
    })
  }

  @Builder
  searchRow(item: ReaderSearchItem) {
    Column() {
      Text(item.title).fontSize(15).fontWeight(FontWeight.Medium).fontColor(C_TEXT).width('100%')
        .maxLines(2).textOverflow({ overflow: TextOverflow.Ellipsis })
      Text(item.preview).fontSize(13).fontColor(C_SUB).width('100%').margin({ top: 4 }).maxLines(2)
        .textOverflow({ overflow: TextOverflow.Ellipsis })
    }
    .width('100%')
    .alignItems(HorizontalAlign.Start)
    .padding({ left: 20, right: 20, top: 12, bottom: 12 })
    .onClick(() => {
      this.openNode(item.id);
    })
  }

  @Builder
  listPane() {
    Column() {
      Row({ space: 10 }) {
        if (this.parents.length > 0) {
          Button('← 上一级').buttonStyle(ButtonStyleMode.NORMAL).height(34).fontSize(13).onClick(() => {
            this.backDir();
          })
        }
        Text(this.parentTitles.length > 0 ? this.parentTitles[this.parentTitles.length - 1] : this.sourceTitle)
          .fontSize(18).fontWeight(FontWeight.Bold).fontColor(C_TEXT).layoutWeight(1).maxLines(1)
          .textOverflow({ overflow: TextOverflow.Ellipsis })
        if (this.parentTitles.length > 0) {
          Text(this.parentTitles[0]).fontSize(12).fontColor(C_SUB).maxLines(1)
        }
      }.width('100%').margin({ bottom: 12 })

      Row({ space: 8 }) {
        TextInput({ placeholder: '搜索考点 / 关键词', text: this.keyword })
          .layoutWeight(1).height(40).fontSize(14).backgroundColor(C_CARD).borderRadius(12)
          .onChange((v: string) => {
            this.keyword = v;
          })
          .onSubmit(() => {
            this.doSearch();
          })
        Button('搜索').height(40).fontSize(14).backgroundColor(C_PRIMARY).onClick(() => {
          this.doSearch();
        })
        if (this.searched || this.keyword.length > 0) {
          Button('清空').height(40).fontSize(14).buttonStyle(ButtonStyleMode.NORMAL).onClick(() => {
            this.clearSearch();
          })
        }
      }.width('100%').margin({ bottom: 12 })

      if (this.loading) {
        Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 30 })
      } else if (this.err.length > 0) {
        Column() {
          Text('加载失败：' + this.err).fontSize(14).fontColor(C_RED)
          Button('重试').margin({ top: 12 }).onClick(() => {
            this.loadToc(this.parents.length > 0 ? this.parents[this.parents.length - 1] : 0);
          })
        }.margin({ top: 24 })
      } else if (this.searched) {
        if (this.searchItems.length === 0) {
          Text('没有匹配的内容').fontSize(15).fontColor(C_SUB).margin({ top: 30 })
        } else {
          Column() {
            Text('搜索到 ' + this.searchItems.length + ' 条').fontSize(13).fontColor(C_SUB)
              .width('100%').padding({ left: 20, top: 12, bottom: 8 })
            ForEach(this.searchItems, (it: ReaderSearchItem, idx: number) => {
              Column() {
                this.searchRow(it)
                if (idx < this.searchItems.length - 1) {
                  Divider().color(C_LINE).margin({ left: 20, right: 20 })
                }
              }
            }, (it: ReaderSearchItem) => '' + it.id)
          }.width('100%').backgroundColor(C_CARD).borderRadius(16)
        }
      } else if (this.items.length === 0) {
        Text('这里还没有内容').fontSize(15).fontColor(C_SUB).margin({ top: 30 })
      } else {
        Column() {
          ForEach(this.items, (it: ReaderTocItem, idx: number) => {
            Column() {
              this.tocRow(it)
              if (idx < this.items.length - 1) {
                Divider().color(C_LINE).margin({ left: 20, right: 20 })
              }
            }
          }, (it: ReaderTocItem) => '' + it.id)
        }.width('100%').backgroundColor(C_CARD).borderRadius(16)
      }
    }.width('100%').alignItems(HorizontalAlign.Start)
  }

  @Builder
  detailPane() {
    Scroll() {
      Column() {
        Row({ space: 10 }) {
          Button('← 返回').buttonStyle(ButtonStyleMode.NORMAL).height(36).fontSize(14).onClick(() => {
            this.detailId = 0;
            this.detail = null;
          })
          Text(this.sourceTitle).fontSize(14).fontColor(C_SUB).layoutWeight(1).maxLines(1)
            .textOverflow({ overflow: TextOverflow.Ellipsis })
        }.width('100%').margin({ bottom: 14 })

        if (this.detailLoading) {
          Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 40 })
        } else if (this.detailErr.length > 0) {
          Column() {
            Text('加载失败：' + this.detailErr).fontSize(14).fontColor(C_RED)
            Button('重试').margin({ top: 12 }).onClick(() => {
              this.openNode(this.detailId);
            })
          }.margin({ top: 24 })
        } else if (this.detail !== null) {
          this.detailCard(this.detail as ReaderNodeDetail)
          Row({ space: 12 }) {
            Button('← 上一节').buttonStyle(ButtonStyleMode.NORMAL).height(40).fontSize(14)
              .enabled((this.detail as ReaderNodeDetail).prev !== null)
              .onClick(() => {
                const p = (this.detail as ReaderNodeDetail).prev;
                if (p !== null) {
                  this.openNode(p.id);
                }
              })
            Blank()
            Button('下一节 →').buttonStyle(ButtonStyleMode.NORMAL).height(40).fontSize(14)
              .enabled((this.detail as ReaderNodeDetail).next !== null)
              .onClick(() => {
                const n = (this.detail as ReaderNodeDetail).next;
                if (n !== null) {
                  this.openNode(n.id);
                }
              })
          }.width('100%').margin({ top: 14 })
        }
      }
      .width('100%')
      .padding({ left: 28, right: 28, top: 20, bottom: 24 })
      .constraintSize({ maxWidth: 1100 })
    }
    .width('100%').height('100%').align(Alignment.Top).backgroundColor(C_BG)
  }

  private crumbText(d: ReaderNodeDetail): string {
    let s: string = '';
    for (let i = 0; i < d.breadcrumb.length - 1; i++) {
      if (i > 0) {
        s += ' / ';
      }
      s += d.breadcrumb[i].title;
    }
    return s;
  }

  @Builder
  detailCard(d: ReaderNodeDetail) {
    Column() {
      if (d.breadcrumb.length > 1) {
        Text(this.crumbText(d)).fontSize(12).fontColor(C_PRIMARY).width('100%')
          .backgroundColor(C_PRIMARY_BG).padding({ left: 10, right: 10, top: 5, bottom: 5 }).borderRadius(8)
          .margin({ bottom: 10 })
      }
      Text(d.title).fontSize(22).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
      if (d.page > 0) {
        Text('原书 p.' + d.page).fontSize(12).fontColor(C_SUB).margin({ top: 6 })
      }
      Divider().color(C_LINE).margin({ top: 12, bottom: 14 })
      Text(d.content.length > 0 ? d.content : '（本节暂无正文）')
        .fontSize(16)
        .fontColor('#1f2937')
        .lineHeight(30)
        .copyOption(CopyOptions.LocalDevice)
        .width('100%')
    }
    .width('100%')
    .alignItems(HorizontalAlign.Start)
    .padding(26)
    .backgroundColor(C_CARD)
    .borderRadius(16)
  }

  build() {
    Stack() {
      if (this.detailId > 0) {
        this.detailPane()
      } else {
        Scroll() {
          Column() {
            if (!this.embedded) {
              Text(this.sourceTitle).fontSize(26).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
                .width('100%').margin({ bottom: 16 })
            }
            this.listPane()
          }
          .width('100%')
          .padding({ left: 28, right: 28, top: this.embedded ? 8 : 20, bottom: 24 })
          .constraintSize({ maxWidth: 1300 })
        }
        .width('100%').height('100%').align(Alignment.Top).backgroundColor(C_BG)
      }
    }.width('100%').height('100%')
  }
}
