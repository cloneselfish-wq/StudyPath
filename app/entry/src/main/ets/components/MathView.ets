import { webview } from '@kit.ArkWeb';

class HeightBridge {
  cb: (h: number) => void = () => {
  };

  onHeight(h: number): void {
    this.cb(h);
  }
}

/**
 * 离线 KaTeX 渲染块：把含 $...$ / $$...$$ 的文本渲染成 HTML，并通过 bridge 回传内容高度。
 */
@Component
export struct MathView {
  @Prop @Watch('onTextChange') text: string = '';
  @Prop fontSize: number = 17;
  @State contentHeight: number = 44;
  private controller: webview.WebviewController = new webview.WebviewController();
  private bridge: HeightBridge = new HeightBridge();
  private loaded: boolean = false;
  private pending: boolean = false;

  aboutToAppear(): void {
    this.bridge.cb = (h: number): void => {
      const clamped: number = Math.max(24, Math.min(2400, Math.round(h)));
      if (Math.abs(clamped - this.contentHeight) > 1) {
        this.contentHeight = clamped;
      }
    };
  }

  onTextChange(): void {
    this.render();
  }

  private render(): void {
    if (!this.loaded) {
      this.pending = true;
      return;
    }
    this.pending = false;
    try {
      this.controller.runJavaScript('window.renderMd(' + JSON.stringify(this.text) + ')');
    } catch (e) {
      // ignore
    }
  }

  build() {
    Web({ src: $rawfile('katex.html'), controller: this.controller })
      .javaScriptAccess(true)
      .domStorageAccess(false)
      .fileAccess(true)
      .zoomAccess(false)
      .horizontalScrollBarAccess(false)
      .verticalScrollBarAccess(false)
      .overviewModeAccess(false)
      .backgroundColor('#00000000')
      .width('100%')
      .height(this.contentHeight)
      .javaScriptProxy({
        object: this.bridge,
        name: 'arkProxy',
        methodList: ['onHeight'],
        controller: this.controller
      })
      .onPageEnd(() => {
        this.loaded = true;
        this.render();
      })
  }
}

/**
 * 纯文本展示（不需要数学渲染时用，省一个 Web 实例）
 */
@Component
export struct PlainView {
  @Prop text: string = '';
  @Prop fs: number = 16;
  @Prop tc: string = '#1f2328';

  build() {
    Text(this.text)
      .fontSize(this.fs)
      .fontColor(this.tc)
      .lineHeight(this.fs * 1.6)
      .width('100%')
  }
}
