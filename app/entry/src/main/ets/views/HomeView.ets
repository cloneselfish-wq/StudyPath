import { apiHome, errMsg, HomeData, NextQ, PoliticsPoint } from '../common/Api';
import { C_BG, C_CARD, C_LINE, C_PRIMARY, C_RED, C_SUB, C_TEXT, C_GREEN } from '../common/Theme';

@Component
export struct HomeView {
  onOpenQ: (module: string, qid: string) => void = (module: string, qid: string) => {
  };
  onGo: (view: string) => void = (view: string) => {
  };
  @State data: HomeData | null = null;
  @State loading: boolean = true;
  @State err: string = '';

  aboutToAppear(): void {
    this.load();
  }

  private async load(): Promise<void> {
    this.loading = true;
    this.err = '';
    try {
      this.data = await apiHome();
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  @Builder
  statCard(label: string, value: string, sub: string, accent: string) {
    Column() {
      Text(label).fontSize(13).fontColor(C_SUB)
      Text(value).fontSize(30).fontWeight(FontWeight.Bold).fontColor(accent).margin({ top: 4 })
      Text(sub).fontSize(12).fontColor(C_SUB).margin({ top: 2 })
    }
    .alignItems(HorizontalAlign.Start)
    .layoutWeight(1)
    .padding(18)
    .backgroundColor(C_CARD)
    .borderRadius(16)
  }

  @Builder
  taskRow(icon: string, title: string, desc: string, action: string, onTap: () => void) {
    Row() {
      Text(icon).fontSize(22).width(36)
      Column() {
        Text(title).fontSize(16).fontWeight(FontWeight.Medium).fontColor(C_TEXT)
        Text(desc).fontSize(12).fontColor(C_SUB).margin({ top: 2 })
      }.alignItems(HorizontalAlign.Start).layoutWeight(1)

      Text(action).fontSize(13).fontColor(C_PRIMARY).padding({ left: 10, right: 6, top: 4, bottom: 4 })
    }
    .width('100%')
    .padding({ top: 12, bottom: 12 })
    .onClick(() => {
      onTap();
    })
  }

  @Builder
  politicsCard(p: PoliticsPoint) {
    Column() {
      Row() {
        Text('每日政治知识点').fontSize(13).fontColor(C_PRIMARY)
        Blank()
        Text(p.date).fontSize(12).fontColor(C_SUB)
      }.width('100%')

      Text(p.title).fontSize(20).fontWeight(FontWeight.Bold).fontColor(C_TEXT).margin({ top: 10 })
      Text(p.content).fontSize(15).fontColor('#374151').lineHeight(25).margin({ top: 8 }).maxLines(4)
        .textOverflow({ overflow: TextOverflow.Ellipsis })
      Text('查看详情 →').fontSize(13).fontColor(C_PRIMARY).margin({ top: 10 })
    }
    .alignItems(HorizontalAlign.Start)
    .width('100%')
    .padding(20)
    .backgroundColor(C_CARD)
    .borderRadius(16)
    .onClick(() => {
      this.onGo('politics');
    })
  }

  @Builder
  nextRow(n: NextQ) {
    Row() {
      Column() {
        Text(n.subject + ' · ' + (n.section_title.length > 0 ? n.section_title : n.chapter))
          .fontSize(12).fontColor(C_SUB).maxLines(1).textOverflow({ overflow: TextOverflow.Ellipsis })
        Text(n.preview.replace(/\n/g, ' ')).fontSize(14).fontColor(C_TEXT).margin({ top: 3 }).maxLines(1)
          .textOverflow({ overflow: TextOverflow.Ellipsis })
      }.alignItems(HorizontalAlign.Start).layoutWeight(1)

      Text('去做 →').fontSize(13).fontColor(C_PRIMARY)
    }
    .width('100%')
    .padding({ top: 12, bottom: 12 })
    .onClick(() => {
      this.onOpenQ(n.module, n.qid);
    })
  }

  @Builder
  body(d: HomeData) {
    Row({ space: 14 }) {
      this.statCard('今日答题', '' + d.today.answered, '答对 ' + d.today.correct + ' 题', C_PRIMARY)
      this.statCard('已刷题', d.questions.done + ' / ' + d.questions.total,
        '错题 ' + d.questions.wrong + ' · 收藏 ' + d.questions.fav, C_TEXT)
      this.statCard('今日单词', '' + d.words.due, '词库核心词 ' + d.words.core_total, C_GREEN)
    }.width('100%').margin({ bottom: 14 })

    Row({ space: 14 }) {
      Column() {
        Text('今日任务').fontSize(17).fontWeight(FontWeight.Bold).fontColor(C_TEXT).margin({ bottom: 4 })
        this.taskRow('∑', '数学一', '660 三本 · 每天推进', '去刷题', () => {
          this.onGo('math');
        })
        Divider().color(C_LINE)
        this.taskRow('∎', '408', '数据结构 / 操作系统 / 计组 / 计网', '去刷题', () => {
          this.onGo('408');
        })
        Divider().color(C_LINE)
        this.taskRow('Aa', '英语单词', '看英文想中文 · 核心词优先', '去背词', () => {
          this.onGo('words');
        })
        Divider().color(C_LINE)
        this.taskRow('✎', '每周作文模板句', '默写 + 背诵，逐句过关', '去默写', () => {
          this.onGo('essay');
        })
        Divider().color(C_LINE)
        this.taskRow('★', '政治', '背诵卡片 · 政治题库 · 核心考案', '去看', () => {
          this.onGo('politics');
        })
      }
      .alignItems(HorizontalAlign.Start)
      .layoutWeight(1)
      .padding(20)
      .backgroundColor(C_CARD)
      .borderRadius(16)

      Column({ space: 14 }) {
        if (d.politics !== null) {
          this.politicsCard(d.politics as PoliticsPoint)
        }
        Column() {
          Text('接下来做这些').fontSize(17).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
          if (d.next_questions.length === 0) {
            Text('都刷完啦，去错题本看看吧').fontSize(14).fontColor(C_SUB).margin({ top: 10 })
          }
          ForEach(d.next_questions, (n: NextQ) => {
            this.nextRow(n)
          }, (n: NextQ) => n.qid)
        }
        .alignItems(HorizontalAlign.Start)
        .width('100%')
        .padding(20)
        .backgroundColor(C_CARD)
        .borderRadius(16)
      }.layoutWeight(1)
    }.width('100%').alignItems(VerticalAlign.Top)
  }

  build() {
    Scroll() {
      Column() {
        Row() {
          Column() {
            Text('今天也要稳稳推进').fontSize(26).fontWeight(FontWeight.Bold).fontColor(C_TEXT)
            Text((this.data !== null ? this.data.date : '') + ' · 按节奏来，一天一点')
              .fontSize(13).fontColor(C_SUB).margin({ top: 4 })
          }.alignItems(HorizontalAlign.Start).layoutWeight(1)

          Button('刷新').buttonStyle(ButtonStyleMode.NORMAL).height(36).fontSize(14).onClick(() => {
            this.load();
          })
        }.width('100%').margin({ bottom: 18 })

        if (this.loading) {
          Text('加载中…').fontSize(15).fontColor(C_SUB).margin({ top: 40 })
        } else if (this.err.length > 0) {
          Column() {
            Text('加载失败：' + this.err).fontSize(14).fontColor(C_RED)
            Button('重试').margin({ top: 12 }).onClick(() => {
              this.load();
            })
          }.margin({ top: 30 })
        } else if (this.data !== null) {
          this.body(this.data as HomeData)
        }
      }
      .width('100%')
      .padding({ left: 28, right: 28, top: 24, bottom: 24 })
      .constraintSize({ maxWidth: 1400 })
    }
    .width('100%')
    .height('100%')
    .backgroundColor(C_BG)
    .align(Alignment.Top)
  }
}
