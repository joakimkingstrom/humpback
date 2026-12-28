/** This browser's time zone: what a schedule's hour is in. */
export const here = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
