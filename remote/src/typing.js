// Type on the TV, then press Enter (follow-up to #409/#410). The bridge's POST /api/text takes
// "enter": true on an Android TV (and an adb_only Fire TV); every other TV answers 400
// err_text_options_android, so the phone only offers it there. Off unless switched on, and kept
// on this phone, like the pointer switch.
export const ENTER_KEY = 'tv.type_enter';

// A bridge TV's kind from /api/tvs. The on-TV app reports none, so it never gets the switch.
export const canPressEnter = (kind) => kind === 'android';

// The /api/text body: "enter" only when asked for, so a TV without it sees the same body as before.
export const textBody = (text, enter = false) => (enter ? { text, enter: true } : { text });

export const enterOn = (read) => read(ENTER_KEY) === '1';
