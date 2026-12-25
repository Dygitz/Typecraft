// The worker distinguishes variable builds. Installed fonts and browser
// downloads still use the standard extensions for their container.
export const formats = {
  ttf: { suffix: '.ttf', label: 'TTF · Desktop' },
  otf: { suffix: '.otf', label: 'OTF · Desktop' },
  woff2: { suffix: '.woff2', label: 'WOFF2 · Web' },
  vttf: { suffix: '-Variable.ttf', label: 'TTF · Variable' },
  vwoff2: { suffix: '-Variable.woff2', label: 'WOFF2 · Variable' },
} as const

export type Format = keyof typeof formats
export type Validation = { format: Format; checks: number; warnings: string[] }
