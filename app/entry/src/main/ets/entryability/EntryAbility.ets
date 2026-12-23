import { AbilityConstant, ConfigurationConstant, UIAbility, Want } from '@kit.AbilityKit';
import { hilog } from '@kit.PerformanceAnalysisKit';
import { window } from '@kit.ArkUI';
import { preferences } from '@kit.ArkData';
import { AppCtx, DEFAULT_BASE } from '../common/Api';

const DOMAIN = 0x0000;

export default class EntryAbility extends UIAbility {
  onCreate(want: Want, launchParam: AbilityConstant.LaunchParam): void {
    try {
      this.context.getApplicationContext().setColorMode(ConfigurationConstant.ColorMode.COLOR_MODE_LIGHT);
    } catch (e) {
      hilog.warn(DOMAIN, 'studypath', 'setColorMode failed');
    }
    AppCtx.ctx = this.context;
    try {
      const pref = preferences.getPreferencesSync(this.context, { name: 'studypath' });
      AppCtx.pref = pref;
      const baseUrl: string = pref.getSync('baseUrl', DEFAULT_BASE) as string;
      const token: string = pref.getSync('token', '') as string;
      const username: string = pref.getSync('username', 'kaoyan') as string;
      AppStorage.setOrCreate('baseUrl', baseUrl.length > 0 ? baseUrl : DEFAULT_BASE);
      AppStorage.setOrCreate('token', token);
      AppStorage.setOrCreate('username', username);
    } catch (e) {
      AppStorage.setOrCreate('baseUrl', DEFAULT_BASE);
      AppStorage.setOrCreate('token', '');
      AppStorage.setOrCreate('username', 'kaoyan');
    }
    hilog.info(DOMAIN, 'studypath', 'Ability onCreate');
  }

  onDestroy(): void {
    hilog.info(DOMAIN, 'studypath', 'Ability onDestroy');
  }

  onWindowStageCreate(windowStage: window.WindowStage): void {
    windowStage.loadContent('pages/Index', (err) => {
      if (err.code) {
        hilog.error(DOMAIN, 'studypath', 'Failed to load content: %{public}s', JSON.stringify(err));
        return;
      }
      hilog.info(DOMAIN, 'studypath', 'Succeeded in loading the content.');
    });
  }

  onWindowStageDestroy(): void {
    hilog.info(DOMAIN, 'studypath', 'Ability onWindowStageDestroy');
  }

  onForeground(): void {
  }

  onBackground(): void {
  }
}
