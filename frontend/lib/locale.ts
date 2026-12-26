import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import fa from "./fa.json";
import help from "./help.json";

export type Preferences = {language: "fa" | "en"; calendar: "persian" | "gregory"; setup: boolean};
export type Adapter = {name:string; address:string; cidr:string; netmask:string; broadcast:string; gateway?:string; profile?:string};
export type Inspection = {rows: Adapter[]; rule?:boolean; unavailable?:boolean};
declare global {
  interface Window {
    desktopNetwork?: {
      run(action:"preferences"|"save", value?:Preferences):Promise<Preferences>;
      run(action:"local"|"cancel",value?:string):Promise<string[]>;
      run(action:"inspect"):Promise<Inspection>;
      run(action:"copy"|"export"|"firewall", value?:string):Promise<boolean>;
    };
  }
}
export const defaults:Preferences = {language:process.env.NEXT_PUBLIC_DESKTOP === "1" ? "fa" : "en", calendar:"persian", setup:false};
void i18n.use(initReactI18next).init({
  lng: defaults.language, fallbackLng:"en", resources:{fa:{translation:{...fa,...help}},en:{translation:{}}},
  keySeparator:false, nsSeparator:false, interpolation:{escapeValue:false}, initAsync:false,
});
export const tr = (key:string) => String(i18n.t(key));
export function applyPreferences(p:Preferences) {
  document.documentElement.lang=p.language;
  document.documentElement.dir=p.language==="fa"?"rtl":"ltr";
  document.documentElement.dataset.calendar=p.calendar;
  void i18n.changeLanguage(p.language);
}
export function locale() {
  if(i18n.language!=="fa" || typeof document==="undefined") return "en-US";
  return document.documentElement.dataset.calendar==="gregory" ? "fa-IR-u-ca-gregory":"fa-IR";
}
export const num = (v:number) => v.toLocaleString(i18n.language==="fa"?"fa-IR":"en-US");
export const date = (v:number|string) => new Date(v).toLocaleString(locale());
export default i18n;
