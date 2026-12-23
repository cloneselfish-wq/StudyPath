import { apiPoliticsList, apiPoliticsToday, errMsg, PoliticsPoint } from '../common/Api';
import { C_BG, C_CARD, C_LINE, C_PRIMARY, C_PRIMARY_BG, C_RED, C_SUB, C_TEXT } from '../common/Theme';

@Component
export struct PoliticsView {
  @State today: PoliticsPoint | null = null;
  @State list: PoliticsPoint[] = [];
  @State loading: boolean = true;
  @State err: string = '';

  aboutToAppear(): void {
    this.load();
  }

  private async load(): Promise<void> {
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

  build() {
    Scroll() {
      Column() {
        Text('政治').fontSize(26).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
        Text('9 月前：每天一个知识点 · 9 月起：每天 33 题模拟（单选 16 + 多选 17）')
          .fontSize(13).fontColor(C_SUB).margin({ top: 4, bottom: 18 })

        if (this.loading) {
          Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 40 })
        } else if (this.err.length > 0) {
          Column() {
            Text('加载失败：' + this.err).fontSize(14).fontColor(C_RED)
            Button('重试').margin({ top: 12 }).onClick(() => {
              this.load();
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
      .width('100%')
      .padding({ left: 28, right: 28, top: 24, bottom: 24 })
      .constraintSize({ maxWidth: 1300 })
    }
    .width('100%').height('100%').align(Alignment.Top).backgroundColor(C_BG)
  }
}
