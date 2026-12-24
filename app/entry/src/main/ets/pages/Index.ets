import { apiModules, errMsg, HubTabConfig, ModuleInfo } from '../common/Api';
import { BooksView } from '../views/BooksView';
import { CardsView } from '../views/CardsView';
import { DailyPolitics } from '../views/DailyPolitics';
import { EssayView } from '../views/EssayView';
import { HomeView } from '../views/HomeView';
import { HubView } from '../views/HubView';
import { LoginView } from '../views/LoginView';
import { ReaderView } from '../views/ReaderView';
import { SettingsView } from '../views/SettingsView';
import { WordsView } from '../views/WordsView';
import { C_BG, C_CARD, C_LINE, C_PRIMARY, C_PRIMARY_BG, C_TEXT } from '../common/Theme';

// 兜底导航（接口未返回前使用；正式导航由后台 modules 表配置驱动，新增模块/科目只需加 DB 配置）
const FALLBACK_MODULES: ModuleInfo[] = [
  { key: 'home', title: '首页', icon: '⌂', kind: 'home', sort: 10, pinned: false, config: {} },
  { key: 'math', title: '数学一', icon: '∑', kind: 'books', sort: 20, pinned: false, config: { subject: '数学一' } },
  { key: '408', title: '408', icon: '∎', kind: 'books', sort: 30, pinned: false, config: { subject: '408' } },
  { key: 'words', title: '单词', icon: 'Aa', kind: 'words', sort: 40, pinned: false, config: {} },
  { key: 'essay', title: '作文句', icon: '✎', kind: 'essay', sort: 50, pinned: false, config: {} },
  {
    key: 'politics', title: '政治', icon: '★', kind: 'hub', sort: 60, pinned: false,
    config: {
      tabs: [
        { kind: 'cards', label: '背诵卡片', deck: 'politics' },
        { kind: 'books', label: '政治题库', subject: '政治' },
        { kind: 'reader', label: '核心考案', source: 'hexinkaoan' },
        { kind: 'daily', label: '每日知识点' }
      ]
    }
  },
  { key: 'settings', title: '设置', icon: '⚙', kind: 'settings', sort: 999, pinned: true, config: {} }
];

@Entry
@Component
struct Index {
  @StorageLink('token') token: string = '';
  @State tab: string = 'home';
  @State openQid: string = '';
  @State modules: ModuleInfo[] = FALLBACK_MODULES;

  aboutToAppear(): void {
    this.loadModules();
  }

  private async loadModules(): Promise<void> {
    try {
      const r = await apiModules();
      if (r.modules.length > 0) {
        this.modules = r.modules;
        // 当前 tab 若已被后台禁用/删除则回首页
        let found: boolean = false;
        for (let i = 0; i < r.modules.length; i++) {
          if (r.modules[i].key === this.tab) {
            found = true;
          }
        }
        if (!found) {
          this.tab = 'home';
        }
      }
    } catch (e) {
      // 接口不可用时保留兜底导航
    }
  }

  private go(view: string): void {
    this.openQid = '';
    this.tab = view;
  }

  private openQuestion(module: string, qid: string): void {
    let target: string = '';
    for (let i = 0; i < this.modules.length; i++) {
      if (this.modules[i].key === module) {
        target = module;
      }
    }
    if (target.length === 0) {
      // 未指定模块时按 qid 前缀兜底到对应题库模块
      if (qid.startsWith('408')) {
        target = '408';
      } else if (qid.startsWith('pol_')) {
        target = 'politics';
      } else {
        target = 'math';
      }
    }
    this.tab = target;
    this.openQid = qid;
  }

  private railModules(pinned: boolean): ModuleInfo[] {
    return this.modules.filter((m: ModuleInfo): boolean => m.pinned === pinned);
  }

  private curModule(): ModuleInfo | null {
    for (let i = 0; i < this.modules.length; i++) {
      if (this.modules[i].key === this.tab) {
        return this.modules[i];
      }
    }
    return null;
  }

  private curKind(): string {
    const m: ModuleInfo | null = this.curModule();
    return m !== null ? m.kind : '';
  }

  private curTitle(): string {
    const m: ModuleInfo | null = this.curModule();
    return m !== null ? m.title : '';
  }

  private curSubject(): string {
    const m: ModuleInfo | null = this.curModule();
    if (m !== null && m.config !== undefined && m.config.subject !== undefined) {
      return m.config.subject;
    }
    return '';
  }

  private curSource(): string {
    const m: ModuleInfo | null = this.curModule();
    if (m !== null && m.config !== undefined && m.config.source !== undefined) {
      return m.config.source;
    }
    return '';
  }

  private curDeck(): string {
    const m: ModuleInfo | null = this.curModule();
    if (m !== null && m.config !== undefined && m.config.deck !== undefined) {
      return m.config.deck;
    }
    return 'politics';
  }

  private curTabs(): HubTabConfig[] {
    const m: ModuleInfo | null = this.curModule();
    if (m !== null && m.config !== undefined && m.config.tabs !== undefined) {
      return m.config.tabs;
    }
    return [];
  }

  @Builder
  navItem(m: ModuleInfo) {
    Column() {
      Text(m.icon)
        .fontSize(22)
        .fontColor(this.tab === m.key ? C_PRIMARY : '#8a90a0')
      Text(m.title)
        .fontSize(12)
        .fontColor(this.tab === m.key ? C_PRIMARY : '#6b7280')
        .margin({ top: 4 })
        .maxLines(1)
        .textOverflow({ overflow: TextOverflow.Ellipsis })
    }
    .width(76)
    .height(64)
    .justifyContent(FlexAlign.Center)
    .backgroundColor(this.tab === m.key ? C_PRIMARY_BG : '#00000000')
    .borderRadius(14)
    .margin({ bottom: 6 })
    .onClick(() => {
      this.go(m.key);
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

      ForEach(this.railModules(false), (m: ModuleInfo) => {
        this.navItem(m)
      }, (m: ModuleInfo) => m.key)

      Blank()

      ForEach(this.railModules(true), (m: ModuleInfo) => {
        this.navItem(m)
      }, (m: ModuleInfo) => m.key)
    }
    .width(96)
    .height('100%')
    .padding({ top: 10, bottom: 10 })
    .backgroundColor(C_CARD)
    .border({ width: { right: 1 }, color: C_LINE })
  }

  @Builder
  content() {
    if (this.curKind() === 'home') {
      HomeView({
        onGo: (v: string): void => {
          this.go(v);
        },
        onOpenQ: (module: string, qid: string): void => {
          this.openQuestion(module, qid);
        }
      })
    } else if (this.curKind() === 'books') {
      BooksView({ subject: this.curSubject(), initialQid: this.openQid })
    } else if (this.curKind() === 'words') {
      WordsView()
    } else if (this.curKind() === 'essay') {
      EssayView()
    } else if (this.curKind() === 'hub') {
      HubView({ title: this.curTitle(), tabs: this.curTabs(), initialQid: this.openQid })
    } else if (this.curKind() === 'reader') {
      ReaderView({ source: this.curSource() })
    } else if (this.curKind() === 'cards') {
      CardsView({ deck: this.curDeck() })
    } else if (this.curKind() === 'daily') {
      DailyPolitics()
    } else if (this.curKind() === 'settings') {
      SettingsView()
    } else {
      Column() {
        Text('未知模块类型：' + this.curKind()).fontSize(15).fontColor(C_TEXT)
      }.width('100%').height('100%').justifyContent(FlexAlign.Center)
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
