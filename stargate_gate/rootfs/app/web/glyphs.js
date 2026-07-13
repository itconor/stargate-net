// 39 Milky Way gate glyphs, rendered with the real SG-1 glyph font
// (glyphs/sg1-glyphs.woff — MIT-licensed sg-dial-sim asset).
// Font mapping: position 1..39 -> chars "A".."Z","a".."m".
// Index 0 = point of origin (Tau'ri / Earth).
(function () {
  var chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklm".split("");
  var names = [
    "Tau'ri", "Crater", "Virgo", "Bootes", "Centaurus", "Libra",
    "Serpens Caput", "Norma", "Scorpius", "Corona Australis", "Scutum",
    "Sagittarius", "Aquila", "Microscopium", "Capricornus", "Piscis Austrinus",
    "Equuleus", "Aquarius", "Pegasus", "Sculptor", "Pisces", "Andromeda",
    "Triangulum", "Aries", "Perseus", "Cetus", "Taurus", "Auriga", "Eridanus",
    "Orion", "Canis Minor", "Monoceros", "Gemini", "Hydra", "Lynx", "Cancer",
    "Sextans", "Leo Minor", "Leo"
  ];

  window.GLYPHS = {
    count: 39,
    symbols: chars,          // index -> font char
    names: names,            // index -> constellation name

    // Saved gates phonebook — famous addresses for the demo; friends' real
    // addresses can be typed into DIAL AN ADDRESS or added here.
    registry: [
      { name: "ABYDOS",  addr: [26, 6, 14, 31, 11, 29] },
      { name: "CHULAK",  addr: [8, 27, 23, 5, 33, 18] },
      { name: "DAKARA",  addr: [3, 19, 29, 12, 2, 37] },
      { name: "TOLLANA", addr: [9, 15, 30, 4, 24, 36] }
    ]
  };
})();
