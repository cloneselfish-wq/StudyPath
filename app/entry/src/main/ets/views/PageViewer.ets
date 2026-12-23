import { image } from '@kit.ImageKit';
import { errMsg, loadPageImage } from '../common/Api';

@Component
export struct PageViewer {
  @Prop tag: string = '';
  @Prop title: string = '原页';
  onClose: () => void = () => {
  };
  onSwitch: (tag: string) => void = (tag: string) => {
  };
  altTags: string[] = [];
  @State pix: image.PixelMap | undefined = undefined;
  @State loading: boolean = true;
  @State err: string = '';
  @State zoom: number = 1;
  @State zoomBase: number = 1;
  @State dx: number = 0;
  @State dy: number = 0;
  @State baseDx: number = 0;
  @State baseDy: number = 0;

  aboutToAppear(): void {
    this.load();
  }

  private async load(): Promise<void> {
    this.loading = true;
    this.err = '';
    this.pix = undefined;
    this.zoom = 1;
    this.zoomBase = 1;
    this.dx = 0;
    this.dy = 0;
    try {
      this.pix = await loadPageImage(this.tag);
    } catch (e) {
      this.err = errMsg(e as Object);
    }
    this.loading = false;
  }

  build() {
    Stack({ alignContent: Alignment.Top }) {
      if (this.pix !== undefined) {
        Image(this.pix as image.PixelMap)
          .objectFit(ImageFit.Contain)
          .width('100%')
          .height('100%')
          .scale({ x: this.zoom, y: this.zoom })
          .translate({ x: this.dx, y: this.dy })
          .gesture(
            GestureGroup(GestureMode.Parallel,
              PinchGesture({ fingers: 2 })
                .onActionStart(() => {
                  this.zoomBase = this.zoom;
                })
                .onActionUpdate((e: GestureEvent) => {
                  this.zoom = Math.max(1, Math.min(5, this.zoomBase * e.scale));
                })
                .onActionEnd(() => {
                  if (this.zoom <= 1.02) {
                    this.zoom = 1;
                    this.dx = 0;
                    this.dy = 0;
                  }
                }),
              PanGesture()
                .onActionStart(() => {
                  this.baseDx = this.dx;
                  this.baseDy = this.dy;
                })
                .onActionUpdate((e: GestureEvent) => {
                  if (this.zoom > 1) {
                    this.dx = this.baseDx + e.offsetX;
                    this.dy = this.baseDy + e.offsetY;
                  }
                })
            )
          )
      }

      if (this.loading) {
        Text('原页加载中…').fontSize(15).fontColor('#ffffff').margin({ top: 120 })
      }
      if (this.err.length > 0) {
        Column() {
          Text('加载失败：' + this.err).fontSize(14).fontColor('#fca5a5')
          Button('重试').margin({ top: 12 }).onClick(() => {
            this.load();
          })
        }.margin({ top: 120 })
      }

      // 顶栏
      Row() {
        Text(this.title).fontSize(15).fontColor('#ffffff').layoutWeight(1)
        if (this.altTags.length > 0) {
          ForEach(this.altTags, (t: string) => {
            Button(t === this.tag ? '当前页' : (t.indexOf('_a_') > 0 ? '答案页' : '题目页'))
              .buttonStyle(ButtonStyleMode.NORMAL)
              .backgroundColor('#33ffffff')
              .fontColor('#ffffff')
              .fontSize(13)
              .height(34)
              .margin({ left: 8 })
              .onClick(() => {
                if (t !== this.tag) {
                  this.onSwitch(t);
                }
              })
          }, (t: string) => t)
        }
        Button('关闭')
          .buttonStyle(ButtonStyleMode.NORMAL)
          .backgroundColor('#ffffff')
          .fontColor('#111827')
          .fontSize(13)
          .height(34)
          .margin({ left: 8 })
          .onClick(() => {
            this.onClose();
          })
      }
      .width('100%')
      .padding({ left: 18, right: 18, top: 12, bottom: 12 })
      .backgroundColor('#99000000')

      Text('双指缩放 · 放大后可拖动 · 点关闭返回')
        .fontSize(12)
        .fontColor('#bbbbbb')
        .width('100%')
        .textAlign(TextAlign.Center)
        .position({ x: 0, y: 0 })
        .offset({ y: '96%' })
    }
    .width('100%')
    .height('100%')
    .backgroundColor('#000000')
  }
}
