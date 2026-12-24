// Kiro's ghost (22-23 Dec): one set of poses for the whole app, so it looks the same everywhere.
// The key screen and the sign-in page can't load this file (nothing else is served before you're
// signed in and unlocked), so they carry their own copy of the body; tests/ghost_check.js checks
// that it's the same shape. Every pose is an inline SVG string, drawn by this file only: it's
// decoration (aria-hidden), never the only way something is said. Its motion lives in app.css and
// stops with reduced motion. The drawing is ours, in the style of Kiro's ghost, not Kiro's artwork.
var KPGhost = (function () {
  "use strict";
  var BODY = "#F4F1FF", INK = "#1B1530", BLUSH = "#FF9EC4", LINE = "#8A94A3";
  var PATH = "M25,58 C25,30 39,14 55,14 C71,14 85,30 85,58 L85,92 Q80,100 74,92 Q68,84 62,92 Q55,100 48,92 Q42,84 36,92 Q30,100 25,92 Z";
  var ROUND = 'fill="none" stroke-linecap="round" stroke-linejoin="round"';
  function body(face) { return '<path class="g-shape" d="' + PATH + '" fill="' + BODY + '"/>' + face; }
  function eyes(dx, dy, ry) {
    ry = ry || 6.5;
    return '<g class="g-eyes"><ellipse cx="' + (46 + dx) + '" cy="' + (50 + dy) + '" rx="4.5" ry="' + ry + '" fill="' + INK + '"/>' +
      '<ellipse cx="' + (64 + dx) + '" cy="' + (50 + dy) + '" rx="4.5" ry="' + ry + '" fill="' + INK + '"/></g>';
  }
  var HAPPY = '<path d="M40,52 Q46,43 52,52 M58,52 Q64,43 70,52" stroke="' + INK + '" stroke-width="4" ' + ROUND + '/>';
  var CHEEKS = '<ellipse cx="38" cy="62" rx="5" ry="3" fill="' + BLUSH + '" opacity=".75"/><ellipse cx="72" cy="62" rx="5" ry="3" fill="' + BLUSH + '" opacity=".75"/>';
  var SMILE = '<path d="M49,63 Q55,69 61,63" stroke="' + INK + '" stroke-width="3" ' + ROUND + '/>';
  function hand(x, y, rx, ry) { return '<ellipse cx="' + x + '" cy="' + y + '" rx="' + (rx || 4.5) + '" ry="' + (ry || 4) + '" fill="' + BODY + '"/>'; }
  function spark(x, y, s, color) {
    // the moving <g> has no transform of its own: a CSS animation would replace it
    return '<g class="g-spark"><path transform="translate(' + x + ',' + y + ') scale(' + s + ')" d="M0,-6 L1.6,-1.6 6,0 1.6,1.6 0,6 -1.6,1.6 -6,0 -1.6,-1.6Z" fill="' + color + '"/></g>';
  }
  // the box he carries when moving house, or a chat off to the archive
  var BOX = '<g class="g-box"><path d="M32,66 L26,58 L50,58 L55,66 Z" fill="#D9A464"/><path d="M78,66 L84,58 L60,58 L55,66 Z" fill="#D9A464"/>' +
    '<rect x="32" y="66" width="46" height="30" rx="2.5" fill="#C48A48"/><rect x="51" y="66" width="8" height="30" fill="#E8C690" opacity=".9"/>' +
    '<path d="M38,88 H46" stroke="#9A6A34" stroke-width="2" stroke-linecap="round"/></g>' + hand(33, 70) + hand(77, 70);

  var POSES = {
    // Nothing needs you: a cup of tea, steam rising
    tea: { box: "0 0 110 106", art: body(HAPPY + CHEEKS + '<path d="M45,63 Q49,66 53,63" stroke="' + INK + '" stroke-width="3" ' + ROUND + '/>') +
      '<g class="g-steam"><path d="M67,60 q-3,-4 0,-8 q3,-4 0,-8" stroke="#C9D0DA" stroke-width="2.2" ' + ROUND + ' opacity=".8"/>' +
      '<path d="M75,60 q3,-4 0,-8 q-3,-4 0,-8" stroke="#C9D0DA" stroke-width="2.2" ' + ROUND + ' opacity=".8"/></g>' +
      '<path d="M82,70 q8,0 8,7 q0,7 -8,7" stroke="#58A6FF" stroke-width="3.2" ' + ROUND + '/>' +
      '<rect x="61" y="65" width="22" height="22" rx="4.5" fill="#58A6FF"/><rect x="61" y="65" width="22" height="4" rx="2" fill="#2F7FE0"/>' +
      hand(61, 77) },
    // Nothing working or waiting: reading a book
    read: { box: "0 0 110 106", art: body(eyes(0, 6, 4.5)) +
      '<path d="M55,68 Q43,62 29,65 L29,82 Q43,79 55,85 Q67,79 81,82 L81,65 Q67,62 55,68 Z" fill="#B392F0"/>' +
      '<path d="M55,67 Q44,61 32,63 L32,79 Q44,77 55,82 Z" fill="#FFFFFF"/><path d="M55,67 Q66,61 78,63 L78,79 Q66,77 55,82 Z" fill="#F1EDFF"/>' +
      '<path d="M37,68 Q44,67 50,70 M37,73 Q44,72 50,75 M60,70 Q66,67 73,68 M60,75 Q66,72 73,73" stroke="#C9C2E6" stroke-width="1.6" ' + ROUND + '/>' +
      hand(30, 73) + hand(80, 73) },
    // No drafts: a blank sheet and a pencil, thinking
    draft: { box: "0 0 116 106", art: body(eyes(5, -1) + '<path d="M51,64 Q55,62 59,64" stroke="' + INK + '" stroke-width="3" ' + ROUND + '/>') +
      '<rect x="88" y="40" width="22" height="29" rx="2.5" fill="#FFFFFF" transform="rotate(7 99 54)"/>' +
      '<g class="g-pencil"><g transform="rotate(-38 88 66)"><rect x="80" y="62.5" width="22" height="7" rx="1" fill="#F5C543"/>' +
      '<rect x="77" y="62.5" width="4" height="7" rx="1.5" fill="#FF9EC4"/><path d="M102,62.5 L109,66 L102,69.5 Z" fill="#F1D9A6"/>' +
      '<path d="M106.5,64.8 L109,66 L106.5,67.2 Z" fill="' + INK + '"/></g></g>' + hand(86, 68) +
      '<circle cx="18" cy="30" r="2.2" fill="' + LINE + '"/><circle cx="12" cy="22" r="3" fill="' + LINE + '"/>' },
    // No chats yet: waving hello
    wave: { box: "0 0 110 106", art: body(eyes(0, 0) + CHEEKS + SMILE) + hand(23, 70) +
      '<g class="g-wave">' + hand(91, 44, 5, 6) + '<path d="M98,33 q5,7 0,14 M103,30 q6,10 0,20" stroke="' + LINE + '" stroke-width="2" ' + ROUND + '/></g>' },
    // Boo! (tap an empty screen's ghost)
    boo: { box: "0 0 110 106", art: body('<circle cx="45" cy="47" r="7" fill="' + INK + '"/><circle cx="65" cy="47" r="7" fill="' + INK + '"/>' +
      '<circle cx="47.5" cy="44.5" r="2" fill="#FFFFFF"/><circle cx="67.5" cy="44.5" r="2" fill="#FFFFFF"/>' +
      '<ellipse cx="55" cy="67" rx="6" ry="7.5" fill="' + INK + '"/>') + hand(19, 50, 5, 6) + hand(91, 50, 5, 6) },
    // Can't reach the Mac: searching with a torch
    search: { box: "0 0 160 106", art: '<path class="g-beam" d="M103,58 L158,38 L158,86 L103,66 Z" fill="rgba(255,224,138,.3)"/>' +
      body(eyes(5, 1)) + '<rect x="86" y="58" width="13" height="8" rx="2" fill="' + LINE + '"/><rect x="98" y="55.5" width="5" height="13" rx="1.5" fill="#C8D1DE"/>' +
      hand(87, 62) },
    // found it (the Mac again), or a job done
    found: { box: "0 0 110 106", art: body(HAPPY + CHEEKS + SMILE) + spark(14, 26, 0.9, "#FFE08A") + spark(98, 18, 0.65, "#C9B6FF") },
    // all of today's prompts used: out of breath
    tired: { box: "0 0 110 106", art: '<g class="g-pant">' + body('<path d="M39,48 H51 M59,48 H71" stroke="' + INK + '" stroke-width="3.5" ' + ROUND + '/>' +
      '<path d="M40,48 A6,5 0 0 0 50,48 Z M60,48 A6,5 0 0 0 70,48 Z" fill="' + INK + '"/>' +
      '<ellipse cx="55" cy="65" rx="4.5" ry="5.5" fill="' + INK + '"/>') + '</g>' +
      '<g class="g-puff"><circle cx="16" cy="66" r="4" fill="#C9D0DA" opacity=".75"/><circle cx="9" cy="60" r="2.6" fill="#C9D0DA" opacity=".55"/></g>' +
      '<path class="g-drop" d="M88,24 Q82,32 85,36 Q88,39 91,36 Q94,32 88,24 Z" fill="#8EC8FF"/>' +
      '<path class="g-drop g-drop2" d="M95,40 Q92,44 93.5,46.5 Q95,48 96.5,46.5 Q98,44 95,40 Z" fill="#8EC8FF"/>' },
    // all resumed: thumbs up
    thumbs: { box: "0 0 110 106", art: body(HAPPY + CHEEKS + SMILE) +
      '<g class="g-thumb"><rect x="84" y="60" width="15" height="13" rx="4" fill="' + BODY + '"/><rect x="86" y="46" width="6.5" height="17" rx="3.2" fill="' + BODY + '"/>' +
      '<path d="M90,64.5 H97.5 M90,68.5 H97.5" stroke="' + INK + '" stroke-width="1.3" opacity=".35" stroke-linecap="round"/></g>' +
      spark(98, 30, 0.75, "#FFE08A") + spark(14, 34, 0.55, "#C9B6FF") },
    // moving house (the sign-in page) or carrying a chat to the archive
    box: { box: "0 0 110 106", art: body(eyes(0, -3) + CHEEKS) + BOX },
    // the hidden fly-by
    fly: { box: "0 0 130 106", art: '<path d="M4,42 H22 M0,56 H20 M6,70 H22" stroke="#C9B6FF" stroke-width="3" ' + ROUND + ' opacity=".7"/>' +
      '<g transform="rotate(14 70 56) translate(15 0)">' + body(eyes(4, 0) + SMILE) + '</g>' }
  };
  // His outfits (24 Dec, Settings): drawn over his head, which is in the same place in every pose but
  // the fly-by (that one goes bare). A hat makes room above him in the drawing. Seasonal follows the date.
  var HATS = {
    santa: '<path d="M33,26 Q36,6 58,4 Q78,3 88,16 L80,22 Q72,12 62,14 Q76,18 77,26 Z" fill="#E5484D"/>' +
      '<rect x="29" y="22" width="50" height="9" rx="4.5" fill="#FFFFFF"/><circle cx="87" cy="18" r="5.5" fill="#FFFFFF"/>',
    party: '<path d="M44,22 L55,-8 L66,22 Z" fill="#B392F0"/><path d="M48,12 L62,12 M46,17 L64,17 M51,5 L59,5" stroke="#FFE08A" stroke-width="2.2"/>' +
      '<circle cx="55" cy="-9" r="4" fill="#FFE08A"/>',
    shades: '<rect x="37" y="43" width="16" height="11" rx="4" fill="#14161A"/><rect x="57" y="43" width="16" height="11" rx="4" fill="#14161A"/>' +
      '<path d="M53,47 H57" stroke="#14161A" stroke-width="2.5"/><path d="M40,45.5 L45,45.5" stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round" opacity=".6"/>',
    witch: '<ellipse cx="55" cy="22" rx="30" ry="5" fill="#2D2440"/><path d="M42,21 L58,-12 Q60,-15 63,-12 L70,21 Z" fill="#3A2F55"/>' +
      '<rect x="42" y="15" width="27" height="5" fill="#B392F0"/>',
    crown: '<path d="M38,24 L38,8 L46,16 L55,4 L64,16 L72,8 L72,24 Z" fill="#F5C543"/><circle cx="55" cy="13" r="2.4" fill="#E5484D"/>' +
      '<circle cx="45" cy="19" r="1.8" fill="#58A6FF"/><circle cx="65" cy="19" r="1.8" fill="#3FB950"/>'
  };
  var OUTFITS = ["classic", "seasonal", "party", "shades", "witch", "crown"];
  var outfit = "classic";
  function seasonal(d) {
    d = d || new Date();
    var m = d.getMonth() + 1, day = d.getDate();
    if ((m === 12 && day === 31) || (m === 1 && day === 1)) return "party";   // New Year's Eve and Day
    if (m === 12 && day <= 26) return "santa";
    if (m === 10 && day >= 24) return "witch";                                // late October
    return "classic";
  }
  function wearing(o) { return o === "seasonal" ? seasonal() : o; }
  function svgIn(name, o, cls) {
    var p = POSES[name];
    if (!p) return "";
    var hat = name === "fly" ? "" : (HATS[wearing(o)] || "");
    var box = p.box;
    if (hat && wearing(o) !== "shades") {
      var b = box.split(" ").map(Number);
      box = b[0] + " " + (b[1] - 18) + " " + b[2] + " " + (b[3] + 18);   // room for the hat
    }
    return '<svg class="ghost g-' + name + (cls ? " " + cls : "") + '" viewBox="' + box + '" aria-hidden="true" focusable="false">' + p.art + hat + "</svg>";
  }
  function svg(name, cls) { return svgIn(name, outfit, cls); }
  function setOutfit(o) { outfit = OUTFITS.indexOf(o) >= 0 ? o : "classic"; }
  return { svg: svg, svgIn: svgIn, poses: Object.keys(POSES), PATH: PATH, outfits: OUTFITS, setOutfit: setOutfit,
           outfit: function () { return outfit; }, seasonal: seasonal, wearing: wearing };
})();
