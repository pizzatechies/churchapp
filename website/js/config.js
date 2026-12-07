// Website settings. Edit this file; the rest of the site reads from it.
window.ECCLESIA_SITE = {
  currency: "KSh",

  // Monthly price of each plan. The plan names and what each includes are in index.html.
  prices: { seed: 10000, harvest: 20000, kingdom: 30000 },
  // Paying yearly costs this many months (10 = two months free).
  yearlyMonths: 10,

  // How people reach you from the "Get started" form. Leave a value empty to hide it.
  contact: {
    email: "info@pizzatechnologies.co.ke",
    whatsapp: "254747354677",   // international format without "+"
    phone: "+254 747 354 677",
  },

  // The live Ecclesia apps, for people who already use them ("Sign in" links).
  // Empty hides them.
  signIn: {
    admin: "https://admin.lifesourcechurch254.co.ke",
    members: "https://members.lifesourcechurch254.co.ke",
    // The church's own app builds, which open the addresses above directly. Empty hides them.
    church: "LifeSource Church",
    apps: {
      android: "downloads/LifeSource-Ecclesia-Connect-1.4.0.apk",
      ios: "https://members.lifesourcechurch254.co.ke",   // added to the Home Screen from Safari, or an App Store link
      ipa: "downloads/LifeSource-Ecclesia-Connect-1.4.0.ipa",   // the iPhone app file (iOS 15 or later), installed with AltStore or Sideloadly
      windows: "",
    },
  },

  // A public demo server (ECCLESIA_DEMO_MODE=1, see the main README). Empty hides the buttons.
  liveDemo: {
    admin: "",      // e.g. "https://demo-admin.example.com"
    members: "",    // e.g. "https://demo-members.example.com"
  },

  // Download links. Empty shows "Coming soon".
  downloads: {
    android: "downloads/Ecclesia-Connect-1.4.0-android.apk",    // or the Google Play listing
    ios: "",        // App Store or TestFlight link. Empty shows the "Add to Home Screen" steps.
    ipa: "downloads/Ecclesia-Connect-1.4.0-iphone.ipa",   // the iPhone app file (iOS 15 or later). Empty hides it.
    windows: "",    // e.g. the GitHub release .exe
    mac: "",
    linux: "",
  },
};
