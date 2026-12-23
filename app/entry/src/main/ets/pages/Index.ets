import { BooksView } from '../views/BooksView';
import { EssayView } from '../views/EssayView';
import { HomeView } from '../views/HomeView';
import { LoginView } from '../views/LoginView';
import { PoliticsView } from '../views/PoliticsView';
import { SettingsView } from '../views/SettingsView';
import { WordsView } from '../views/WordsView';
import { C_BG, C_CARD, C_LINE, C_PRIMARY, C_PRIMARY_BG } from '../common/Theme';

@Entry
@Component
struct Index {
  @StorageLink('token') token: string = '';
  @State tab: string = 'home';
  @State openQid: string = '';

  private go(view: string): void {
    this.openQid = '';
    this.tab = view;
  }

  private openQuestion(qid: string): void {
    this.openQid = qid;
    if (qid.startsWith('408')) {
      this.tab = '408';
    } else {
      this.tab = 'math';
    }
  }

  @Builder
  navItem(key: string, icon: string, label: string) {
    Column() {
      Text(icon)
        .fontSize(22)
        .fontColor(this.tab === key ? C_PRIMARY : '#8a90a0')
      Text(label)
        .fontSize(12)
        .fontColor(this.tab === key ? C_PRIMARY : '#6b7280')
        .margin({ top: 4 })
    }
    .width(76)
    .height(64)
    .justifyContent(FlexAlign.Center)
    .backgroundColor(this.tab === key ? C_PRIMARY_BG : '#00000000')
    .borderRadius(14)
    .margin({ bottom: 6 })
    .onClick(() => {
      this.go(key);
    })
  }

  @Builder
  rail() {
    Column() {
      Column() {
        Text('SP').fontSize(18).fontWeight(FontWeight.Bold).fontColor('#ffffff')
      }
      .width(44).height(44).borderRadius(12).backgroundColor(C_PRIMARY)
      .justifyContent(FlexAlign.Center)
      .margin({ top: 6, bottom: 22 })

      this.navItem('home', '⌂', '首页')
      this.navItem('math', '∑', '数学一')
      this.navItem('408', '∎', '408')
      this.navItem('words', 'Aa', '单词')
      this.navItem('essay', '✎', '作文句')
      this.navItem('politics', '★', '政治')
      Blank()
      this.navItem('settings', '⚙', '设置')
    }
    .width(96)
    .height('100%')
    .padding({ top: 10, bottom: 10 })
    .backgroundColor(C_CARD)
    .border({ width: { right: 1 }, color: C_LINE })
  }

  @Builder
  content() {
    if (this.tab === 'home') {
      HomeView({
        onGo: (v: string): void => {
          this.go(v);
        },
        onOpenQ: (qid: string): void => {
          this.openQuestion(qid);
        }
      })
    } else if (this.tab === 'math') {
      BooksView({ subject: '数学一', initialQid: this.openQid })
    } else if (this.tab === '408') {
      BooksView({ subject: '408', initialQid: this.openQid })
    } else if (this.tab === 'words') {
      WordsView()
    } else if (this.tab === 'essay') {
      EssayView()
    } else if (this.tab === 'politics') {
      PoliticsView()
    } else if (this.tab === 'settings') {
      SettingsView()
    }
  }

  build() {
    if (this.token.length === 0) {
      LoginView()
    } else {
      Row() {
        this.rail()
        Column() {
          this.content()
        }
        .layoutWeight(1)
        .height('100%')
      }
      .width('100%')
      .height('100%')
      .backgroundColor(C_BG)
    }
  }
}
