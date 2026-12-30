import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type Locale = "en" | "my" | "th" | "zh";
export type Theme = "dark" | "light";

const COPY: Record<Locale, Record<string, string>> = {
  en: { home: "Home", movieRecapper: "Movie Recapper", storyMaker: "StoryMaker", subtitles: "Subtitle Editor", lipSync: "Lip Sync Studio", settings: "Settings", system: "System", mediaWorkspace: "Media workspace", workspaceSubtitle: "A calm, private place to turn ideas into watchable stories.", localCreator: "LOCAL CREATOR STUDIO", ready: "Ready on this Mac", wallpaper: "Wallpaper", language: "Language", dark: "Dark", light: "Light", aiKeys: "AI keys & models" },
  my: { home: "ပင်မ", movieRecapper: "Movie Recapper", storyMaker: "StoryMaker", subtitles: "စာတန်းထိုး တည်းဖြတ်", lipSync: "Lip Sync Studio", settings: "ဆက်တင်များ", system: "စနစ်", mediaWorkspace: "မီဒီယာ အလုပ်ခွင်", workspaceSubtitle: "အကြံဉာဏ်များကို ကြည့်ရှုနိုင်သော ဇာတ်လမ်းများအဖြစ် ပြောင်းလဲရန် သီးသန့်နေရာ။", localCreator: "LOCAL CREATOR STUDIO", ready: "ဤ Mac တွင် အသင့်ဖြစ်သည်", wallpaper: "နောက်ခံပုံ", language: "ဘာသာစကား", dark: "အမှောင်", light: "အလင်း", aiKeys: "AI သော့များနှင့် မော်ဒယ်များ" },
  th: { home: "หน้าหลัก", movieRecapper: "Movie Recapper", storyMaker: "StoryMaker", subtitles: "แก้ไขคำบรรยาย", lipSync: "Lip Sync Studio", settings: "การตั้งค่า", system: "ระบบ", mediaWorkspace: "พื้นที่ทำงานสื่อ", workspaceSubtitle: "พื้นที่ส่วนตัวที่สงบสำหรับเปลี่ยนไอเดียให้เป็นเรื่องราวที่รับชมได้", localCreator: "LOCAL CREATOR STUDIO", ready: "พร้อมใช้งานบน Mac นี้", wallpaper: "วอลเปเปอร์", language: "ภาษา", dark: "มืด", light: "สว่าง", aiKeys: "คีย์ AI และโมเดล" },
  zh: { home: "首页", movieRecapper: "Movie Recapper", storyMaker: "StoryMaker", subtitles: "字幕编辑器", lipSync: "Lip Sync Studio", settings: "设置", system: "系统", mediaWorkspace: "媒体工作区", workspaceSubtitle: "一个安静、私密的空间，把想法变成可观看的故事。", localCreator: "LOCAL CREATOR STUDIO", ready: "此 Mac 已就绪", wallpaper: "壁纸", language: "语言", dark: "深色", light: "浅色", aiKeys: "AI 密钥和模型" },
};

type Preferences = { locale: Locale; theme: Theme; setLocale: (locale: Locale) => void; setTheme: (theme: Theme) => void; t: (key: string) => string };
const Context = createContext<Preferences | null>(null);

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [locale, setLocale] = useState<Locale>(() => (localStorage.getItem("movie-recapper.locale") as Locale) || "en");
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem("movie-recapper.theme") as Theme) || "dark");
  useEffect(() => { localStorage.setItem("movie-recapper.locale", locale); document.documentElement.lang = locale; }, [locale]);
  useEffect(() => { localStorage.setItem("movie-recapper.theme", theme); document.documentElement.dataset.theme = theme; }, [theme]);
  const value = useMemo(() => ({ locale, theme, setLocale, setTheme, t: (key: string) => COPY[locale][key] ?? COPY.en[key] ?? key }), [locale, theme]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function usePreferences() {
  const value = useContext(Context);
  if (!value) throw new Error("usePreferences must be used inside PreferencesProvider");
  return value;
}
