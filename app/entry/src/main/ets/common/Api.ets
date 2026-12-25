import { http } from '@kit.NetworkKit';
import { preferences } from '@kit.ArkData';
import { common } from '@kit.AbilityKit';
import { image } from '@kit.ImageKit';
// 私有后端地址放在本地未跟踪文件 LocalOverrides.ets（示例见 LocalOverrides.example.ets）。
// ⚠️ 请勿把真实服务器地址写进已跟踪的源码；克隆后先复制示例文件再构建。
import { PRIVATE_DEFAULT_BASE } from './LocalOverrides';

export const DEFAULT_BASE: string = PRIVATE_DEFAULT_BASE;

export class AppCtx {
  static ctx: common.UIAbilityContext | undefined = undefined;
  static pref: preferences.Preferences | undefined = undefined;
}

export class ApiError extends Error {
  status: number;
  constructor(msg: string, status: number) {
    super(msg);
    this.status = status;
  }
}

// ------------------------------------------------------------------ models
export interface LoginResp {
  token: string;
  username: string;
}

export interface HomeQuestions {
  total: number;
  done: number;
  wrong: number;
  fav: number;
}

export interface HomeToday {
  answered: number;
  correct: number;
}

export interface NextQ {
  module: string;
  subject: string;
  qid: string;
  book: string;
  chapter: string;
  section_title: string;
  qnum: number;
  preview: string;
}

export interface HomeWords {
  due: number;
  core_total: number;
}

export interface PoliticsPoint {
  date: string;
  title: string;
  content: string;
  source?: string;
}

export interface HomeData {
  date: string;
  questions: HomeQuestions;
  today: HomeToday;
  next_questions: NextQ[];
  words: HomeWords;
  politics: PoliticsPoint | null;
}

export interface GroupInfo {
  chapter: string;
  section: string;
  name: string;
  total: number;
  done: number;
  wrong: number;
  fav: number;
}

export interface BookInfo {
  code: string;
  subject: string;
  title: string;
  qtypes: string[];
  total: number;
  done: number;
  groups: GroupInfo[];
}

export interface BooksResp {
  books: BookInfo[];
}

export interface QItem {
  id: string;
  book: string;
  qnum: number;
  qtype: string;
  chapter: string;
  section: string;
  section_title: string;
  preview: string;
  status: string;
  fav: boolean;
}

export interface QuestionsResp {
  total: number;
  items: QItem[];
}

export interface QuestionDetail {
  id: string;
  book: string;
  subject: string;
  qnum: number;
  qtype: string;
  group: string;
  chapter: string;
  section: string;
  section_title: string;
  stem: string;
  options: string;
  answer_short: string;
  analysis: string;
  has_answer: boolean;
  status: string;
  fav: boolean;
  page: number;
  page_tag: string;
  page_url: string;
  answer_page: number;
  answer_page_tag: string;
  answer_page_url: string;
}

export interface SimpleOk {
  ok: boolean;
}

export interface WordItem {
  id: number;
  word: string;
  phonetic: string;
  meaning: string;
  meaning_short: string;
  is_core: number;
  box: number;
}

export interface WordsResp {
  items: WordItem[];
}

export interface WordGradeResp {
  ok: boolean;
  box: number;
  due_at: string;
}

export interface EssayItem {
  id: number;
  week: number;
  seq: number;
  zh: string;
  en: string;
  passed: number;
  tries: number;
}

export interface EssayResp {
  week: number;
  items: EssayItem[];
}

export interface PoliticsListResp {
  items: PoliticsPoint[];
}

export interface PoliticsCardSource {
  category: string;
  source: string;
  count: number;
}

export interface PoliticsCardCategory {
  category: string;
  count: number;
  sources: PoliticsCardSource[];
}

export interface PoliticsCardsMeta {
  categories: PoliticsCardCategory[];
}

export interface PoliticsCardItem {
  id: number;
  category: string;
  source: string;
  seq: number;
  title: string;
  preview: string;
  page: number;
}

export interface PoliticsCardsResp {
  total: number;
  items: PoliticsCardItem[];
}

export interface PoliticsCardRef {
  id: number;
  title: string;
}

export interface PoliticsCardDetail {
  id: number;
  category: string;
  source_id: string;
  source: string;
  book: string;
  seq: number;
  title: string;
  content: string;
  page: number;
  updated_at: string;
  prev: PoliticsCardRef | null;
  next: PoliticsCardRef | null;
}

export interface HubTabConfig {
  kind: string;
  label: string;
  deck?: string;
  subject?: string;
  source?: string;
}

export interface ModuleConfig {
  subject?: string;
  source?: string;
  deck?: string;
  tabs?: HubTabConfig[];
}

export interface ModuleInfo {
  key: string;
  title: string;
  icon: string;
  kind: string;
  sort: number;
  pinned: boolean;
  config: ModuleConfig;
}

export interface ModulesResp {
  modules: ModuleInfo[];
}

export interface ReaderSource {
  id: string;
  title: string;
  subtitle: string;
  count: number;
}

export interface ReaderSourcesResp {
  sources: ReaderSource[];
}

export interface ReaderTocItem {
  id: number;
  title: string;
  level: number;
  page: number;
  children: number;
  leaf: boolean;
}

export interface ReaderTocResp {
  source: string;
  parent: number;
  items: ReaderTocItem[];
}

export interface ReaderRef {
  id: number;
  title: string;
}

export interface ReaderCrumb {
  id: number;
  title: string;
}

export interface ReaderNodeDetail {
  id: number;
  source_id: string;
  source_title: string;
  parent_id: number;
  title: string;
  content: string;
  page: number;
  breadcrumb: ReaderCrumb[];
  prev: ReaderRef | null;
  next: ReaderRef | null;
}

export interface ReaderSearchItem {
  id: number;
  title: string;
  preview: string;
  page: number;
}

export interface ReaderSearchResp {
  items: ReaderSearchItem[];
}

export interface CardOption {
  k: string;
  t: string;
}

export interface PingResp {
  ok: boolean;
  ts: string;
}

// ------------------------------------------------------------------ session
export function getBase(): string {
  const b: string = AppStorage.get<string>('baseUrl') ?? DEFAULT_BASE;
  return b.endsWith('/') ? b.substring(0, b.length - 1) : b;
}

export function getToken(): string {
  return AppStorage.get<string>('token') ?? '';
}

export function savePref(key: string, val: string): void {
  if (AppCtx.pref) {
    AppCtx.pref.putSync(key, val);
    AppCtx.pref.flush();
  }
}

export function setSession(token: string, username: string): void {
  AppStorage.setOrCreate('token', token);
  AppStorage.setOrCreate('username', username);
  savePref('token', token);
  savePref('username', username);
}

export function clearSession(): void {
  AppStorage.setOrCreate('token', '');
  AppStorage.setOrCreate('username', '');
  savePref('token', '');
  savePref('username', '');
}

export function setBaseUrl(url: string): void {
  let u: string = url.trim();
  if (u.endsWith('/')) {
    u = u.substring(0, u.length - 1);
  }
  AppStorage.setOrCreate('baseUrl', u);
  savePref('baseUrl', u);
}

// ------------------------------------------------------------------ http core
export async function rawRequest(path: string, method: http.RequestMethod, body: string = '',
  auth: boolean = true): Promise<string> {
  const req = http.createHttp();
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (auth) {
    const tok: string = getToken();
    if (tok.length > 0) {
      headers['Authorization'] = 'Bearer ' + tok;
    }
  }
  const url: string = getBase() + path;
  try {
    const resp = await req.request(url, {
      method: method,
      header: headers,
      extraData: body,
      expectDataType: http.HttpDataType.STRING,
      connectTimeout: 10000,
      readTimeout: 20000
    });
    const text: string = resp.result as string;
    if (resp.responseCode < 200 || resp.responseCode >= 300) {
      let msg: string = 'HTTP ' + resp.responseCode;
      try {
        const eo: Record<string, Object> = JSON.parse(text) as Record<string, Object>;
        const det: Object | undefined = eo['detail'];
        if (det !== undefined) {
          msg = String(det);
        }
      } catch (e) {
        // ignore parse failure
      }
      if (resp.responseCode === 401 && auth) {
        // 会话失效（如服务端重建/清理过 session）：清掉本地旧 token，界面自动回到登录页
        clearSession();
        throw new ApiError('登录已失效，请重新登录', 401);
      }
      throw new ApiError(msg, resp.responseCode);
    }
    return text;
  } finally {
    req.destroy();
  }
}

export async function apiGet<T>(path: string): Promise<T> {
  const text: string = await rawRequest(path, http.RequestMethod.GET);
  return JSON.parse(text) as T;
}

export async function apiPost<T>(path: string, bodyObj: string): Promise<T> {
  const text: string = await rawRequest(path, http.RequestMethod.POST, bodyObj);
  return JSON.parse(text) as T;
}

export function errMsg(e: Object): string {
  if (e instanceof ApiError) {
    return (e as ApiError).message;
  }
  const er: Error = e as Error;
  if (er && er.message) {
    return er.message;
  }
  return String(e);
}

// ------------------------------------------------------------------ endpoints
export async function login(username: string, password: string): Promise<LoginResp> {
  const body: string = JSON.stringify({ 'username': username, 'password': password } as Record<string, string>);
  const text: string = await rawRequest('/api/login', http.RequestMethod.POST, body, false);
  return JSON.parse(text) as LoginResp;
}

export async function pingServer(baseOverride: string = ''): Promise<PingResp> {
  const req = http.createHttp();
  try {
    let base: string = baseOverride.length > 0 ? baseOverride : getBase();
    if (base.endsWith('/')) {
      base = base.substring(0, base.length - 1);
    }
    const resp = await req.request(base + '/api/ping', {
      method: http.RequestMethod.GET,
      connectTimeout: 8000,
      readTimeout: 10000
    });
    if (resp.responseCode !== 200) {
      throw new ApiError('HTTP ' + resp.responseCode, resp.responseCode);
    }
    return JSON.parse(resp.result as string) as PingResp;
  } finally {
    req.destroy();
  }
}

export function apiHome(): Promise<HomeData> {
  return apiGet<HomeData>('/api/home');
}

export function apiBooks(): Promise<BooksResp> {
  return apiGet<BooksResp>('/api/books');
}

export async function apiQuestions(book: string, chapter: string, section: string, status: string,
  qtype: string, limit: number, offset: number): Promise<QuestionsResp> {
  let q: string = '?book=' + encodeURIComponent(book) + '&limit=' + limit + '&offset=' + offset;
  if (chapter.length > 0) {
    q += '&chapter=' + encodeURIComponent(chapter);
  }
  if (section.length > 0) {
    q += '&section=' + encodeURIComponent(section);
  }
  if (qtype.length > 0) {
    q += '&qtype=' + encodeURIComponent(qtype);
  }
  if (status.length > 0) {
    q += '&status=' + encodeURIComponent(status);
  }
  return apiGet<QuestionsResp>('/api/questions' + q);
}

export function apiQuestion(qid: string): Promise<QuestionDetail> {
  return apiGet<QuestionDetail>('/api/questions/' + encodeURIComponent(qid));
}

export function apiSetProgress(qid: string, status: string): Promise<SimpleOk> {
  return apiPost<SimpleOk>('/api/questions/' + encodeURIComponent(qid) + '/progress',
    JSON.stringify({ 'status': status } as Record<string, string>));
}

export function apiSetFav(qid: string, on: boolean): Promise<SimpleOk> {
  return apiPost<SimpleOk>('/api/questions/' + encodeURIComponent(qid) + '/favorite',
    JSON.stringify({ 'on': on } as Record<string, boolean>));
}

export function apiWords(limit: number): Promise<WordsResp> {
  return apiGet<WordsResp>('/api/words/queue?limit=' + limit);
}

export function apiGradeWord(wid: number, grade: string): Promise<WordGradeResp> {
  return apiPost<WordGradeResp>('/api/words/' + wid + '/grade',
    JSON.stringify({ 'grade': grade } as Record<string, string>));
}

export function apiEssay(week: number = 0): Promise<EssayResp> {
  return apiGet<EssayResp>('/api/essay/current' + (week > 0 ? '?week=' + week : ''));
}

export function apiGradeEssay(sid: number, passed: boolean): Promise<SimpleOk> {
  return apiPost<SimpleOk>('/api/essay/' + sid + '/grade',
    JSON.stringify({ 'passed': passed } as Record<string, boolean>));
}

export function apiPoliticsToday(): Promise<PoliticsPoint> {
  return apiGet<PoliticsPoint>('/api/politics/today');
}

export function apiPoliticsList(): Promise<PoliticsListResp> {
  return apiGet<PoliticsListResp>('/api/politics/list?limit=60');
}

export function apiPoliticsCardsMeta(): Promise<PoliticsCardsMeta> {
  return apiGet<PoliticsCardsMeta>('/api/politics/cards/meta');
}

export async function apiPoliticsCards(category: string, source: string, q: string, limit: number,
  offset: number): Promise<PoliticsCardsResp> {
  let url: string = '/api/politics/cards?limit=' + limit + '&offset=' + offset;
  if (category.length > 0) {
    url += '&category=' + encodeURIComponent(category);
  }
  if (source.length > 0) {
    url += '&source=' + encodeURIComponent(source);
  }
  if (q.length > 0) {
    url += '&q=' + encodeURIComponent(q);
  }
  return apiGet<PoliticsCardsResp>(url);
}

export function apiPoliticsCard(cid: number): Promise<PoliticsCardDetail> {
  return apiGet<PoliticsCardDetail>('/api/politics/cards/' + cid);
}

export function apiModules(): Promise<ModulesResp> {
  return apiGet<ModulesResp>('/api/modules');
}

export function apiCardsMeta(deck: string): Promise<PoliticsCardsMeta> {
  return apiGet<PoliticsCardsMeta>('/api/cards/meta?deck=' + encodeURIComponent(deck));
}

export async function apiCards(deck: string, category: string, source: string, q: string, limit: number,
  offset: number): Promise<PoliticsCardsResp> {
  let url: string = '/api/cards?deck=' + encodeURIComponent(deck) + '&limit=' + limit + '&offset=' + offset;
  if (category.length > 0) {
    url += '&category=' + encodeURIComponent(category);
  }
  if (source.length > 0) {
    url += '&source=' + encodeURIComponent(source);
  }
  if (q.length > 0) {
    url += '&q=' + encodeURIComponent(q);
  }
  return apiGet<PoliticsCardsResp>(url);
}

export function apiCard(cid: number): Promise<PoliticsCardDetail> {
  return apiGet<PoliticsCardDetail>('/api/cards/' + cid);
}

export function apiReaderSources(): Promise<ReaderSourcesResp> {
  return apiGet<ReaderSourcesResp>('/api/reader/sources');
}

export function apiReaderToc(source: string, parent: number): Promise<ReaderTocResp> {
  return apiGet<ReaderTocResp>('/api/reader/' + encodeURIComponent(source) + '/toc?parent=' + parent);
}

export function apiReaderSearch(source: string, q: string): Promise<ReaderSearchResp> {
  return apiGet<ReaderSearchResp>('/api/reader/' + encodeURIComponent(source) + '/search?q=' +
    encodeURIComponent(q));
}

export function apiReaderNode(nid: number): Promise<ReaderNodeDetail> {
  return apiGet<ReaderNodeDetail>('/api/reader/node/' + nid);
}

// ------------------------------------------------------------------ image loader (with auth header)
export async function loadPageImage(tag: string): Promise<image.PixelMap> {
  const req = http.createHttp();
  const headers: Record<string, string> = {};
  const tok: string = getToken();
  if (tok.length > 0) {
    headers['Authorization'] = 'Bearer ' + tok;
  }
  const url: string = getBase() + '/api/page/' + encodeURIComponent(tag);
  try {
    const resp = await req.request(url, {
      method: http.RequestMethod.GET,
      header: headers,
      expectDataType: http.HttpDataType.ARRAY_BUFFER,
      connectTimeout: 10000,
      readTimeout: 40000
    });
    if (resp.responseCode !== 200) {
      throw new ApiError('HTTP ' + resp.responseCode, resp.responseCode);
    }
    const buf: ArrayBuffer = resp.result as ArrayBuffer;
    const src: image.ImageSource = image.createImageSource(buf);
    const pm: image.PixelMap = await src.createPixelMap();
    return pm;
  } finally {
    req.destroy();
  }
}
