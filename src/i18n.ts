function language() {
  const steam = (window as Window & { LocalizationManager?: { m_strLanguage?: string } })
    .LocalizationManager?.m_strLanguage;
  return /^(zh|[st]chinese)/i.test(steam || navigator.language);
}

const zh = language();
export const t = (cn: string, en: string) => (zh ? cn : en);
