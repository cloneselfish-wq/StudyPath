import { HubTabConfig } from '../common/Api';
import { C_BG, C_CARD, C_CHIP, C_PRIMARY, C_PRIMARY_BG, C_SUB, C_TEXT } from '../common/Theme';
import { BooksView } from './BooksView';
import { CardsView } from './CardsView';
import { DailyPolitics } from './DailyPolitics';
import { ReaderView } from './ReaderView';

// 通用「内容中心」容器：按后台 modules.config.tabs 配置组合 卡片 / 题库 / 阅读库 / 每日知识点 等轮子
@Component
export struct HubView {
  @Prop title: string = '';
  @Prop tabs: HubTabConfig[] = [];
  @Prop initialQid: string = '';
  @State active: number = 0;
  @State bookTab: number = -1;

  aboutToAppear(): void {
    for (let i = 0; i < this.tabs.length; i++) {
      if (this.tabs[i].kind === 'books' && this.bookTab < 0) {
        this.bookTab = i;
      }
    }
    if (this.initialQid.length > 0 && this.bookTab >= 0) {
      this.active = this.bookTab;
    }
  }

  private activeTab(): HubTabConfig | null {
    if (this.active >= 0 && this.active < this.tabs.length) {
      return this.tabs[this.active];
    }
    return null;
  }

  private kindOf(i: number): string {
    if (i >= 0 && i < this.tabs.length) {
      return this.tabs[i].kind;
    }
    return '';
  }

  private strOf(s: string | undefined): string {
    return s !== undefined ? s : '';
  }

  @Builder
  tabChip(label: string, idx: number) {
    Text(label)
      .fontSize(14)
      .fontColor(this.active === idx ? C_PRIMARY : C_SUB)
      .fontWeight(this.active === idx ? FontWeight.Medium : FontWeight.Normal)
      .backgroundColor(this.active === idx ? C_CARD : '#00000000')
      .padding({ left: 16, right: 16, top: 8, bottom: 8 })
      .borderRadius(12)
      .onClick(() => {
        this.active = idx;
      })
  }

  @Builder
  tabContent(t: HubTabConfig) {
    if (t.kind === 'cards') {
      CardsView({ deck: this.strOf(t.deck).length > 0 ? this.strOf(t.deck) : 'politics', embedded: true })
    } else if (t.kind === 'books') {
      BooksView({
        subject: this.strOf(t.subject),
        initialQid: this.initialQid,
        embedded: true
      })
    } else if (t.kind === 'reader') {
      ReaderView({ source: this.strOf(t.source), embedded: true })
    } else if (t.kind === 'daily') {
      DailyPolitics({ embedded: true })
    } else {
      Text('未知内容类型：' + t.kind).fontSize(14).fontColor(C_SUB).margin({ top: 30 })
    }
  }

  build() {
    Column() {
      Row({ space: 10 }) {
        Text(this.title).fontSize(26).fontWeight(FontWeight.Bold).fontColor(C_TEXT).layoutWeight(1)
        Row() {
          ForEach(this.tabs, (t: HubTabConfig, idx: number) => {
            this.tabChip(t.label, idx)
          }, (t: HubTabConfig, idx: number) => t.kind + '|' + idx)
        }
        .backgroundColor(C_CHIP)
        .padding(4)
        .borderRadius(16)
      }
      .width('100%')
      .padding({ left: 28, right: 28, top: 24, bottom: 12 })

      Column() {
        if (this.kindOf(this.active).length > 0) {
          this.tabContent(this.tabs[this.active] as HubTabConfig)
        }
      }
      .width('100%')
      .layoutWeight(1)
    }
    .width('100%')
    .height('100%')
    .backgroundColor(C_BG)
  }
}
