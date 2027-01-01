import bot from "./assets/badges/bot-badge.png";
import broadcaster from "./assets/badges/broadcaster.png";
import epicGifter from "./assets/badges/epic-gifter-2026.png";
import gastly from "./assets/badges/gastly.png";
import goldenIguana from "./assets/badges/golden-iguana.png";
import moderator from "./assets/badges/moderator.png";
import aga from "./assets/emotes/aga.webp";
import clueless from "./assets/emotes/Clueless.webp";
import egg from "./assets/emotes/egg.webp";
import ez from "./assets/emotes/EZ.webp";
import hiiiStill from "./assets/emotes/hiii-static.webp";
import hiii from "./assets/emotes/hiii.webp";
import letsgoStill from "./assets/emotes/LETSGO-static.webp";
import letsgo from "./assets/emotes/LETSGO.webp";
import patsStill from "./assets/emotes/pats-static.webp";
import pats from "./assets/emotes/pats.webp";
import paus from "./assets/emotes/paus.webp";
import peepoHappy from "./assets/emotes/peepoHappy.webp";
import peepoSad from "./assets/emotes/peepoSad.webp";
import prayge from "./assets/emotes/Prayge.webp";

export const badges = {
  broadcaster: { title: "Broadcaster", src: broadcaster.src },
  moderator: { title: "Moderator", src: moderator.src },
  bot: { title: "Chat Bot", src: bot.src },
};

/** 7TV emotes, which replace these words in messages. Animated ones also have a still picture for reduced motion. */
export const emotes: Record<string, { image: ImageMetadata; still?: ImageMetadata }> = {
  Clueless: { image: clueless },
  EZ: { image: ez },
  LETSGO: { image: letsgo, still: letsgoStill },
  Prayge: { image: prayge },
  aga: { image: aga },
  egg: { image: egg },
  hiii: { image: hiii, still: hiiiStill },
  pats: { image: pats, still: patsStill },
  paus: { image: paus },
  peepoHappy: { image: peepoHappy },
  peepoSad: { image: peepoSad },
};

/** People in the chats, with their Twitch name colors and badges. */
export const people = {
  // Real people who agreed to be shown here
  alfrdBot: { color: "#5f9ea0", badge: null },
  neo_sprout: { color: "#5fd700", badge: { title: "Epic Gifter 2026", src: epicGifter.src } },
  Alfred77: { color: "#daa520", badge: { title: "Golden Iguana", src: goldenIguana.src } },
  skaj1_: { color: "#00ff7f", badge: { title: "Gastly", src: gastly.src } },
  // Real accounts. The first one has no name color of its own; the color of the other (#b22222) is lightened, because it is too dark here.
  where_is_junglerin: { color: "#ff4500", badge: null },
  fiwi333: { color: "#e05656", badge: null },
  // Made-up viewers, with names that nobody had on Twitch on January 1, 2027
  gravelgary_: { color: "#ff7f50", badge: null },
  pearl_debt: { color: "#1e90ff", badge: null },
  nofortagain: { color: "#ff69b4", badge: null },
  onemoreseed_: { color: "#9acd32", badge: null },
};

export type Person = keyof typeof people;

/** Real replies of the bot from January 1, 2027. Only the links are made up. */
export const replies = {
  join: "I'm in your channel now. Linked Minecraft account: neosprout. If it's wrong, type +link <nickname>. peepoHappy",
  session:
    "neosprout Session Stats (3h32m, 19h ago): • nethers: 14 (3:56 avg, 3.96 nph, 1772 rpe) • first structures: 2 (5:47 avg) • https://is.gd/example",
  nethers: "neosprout Session Nethers (19h ago): 14 (3:56 avg, 3.96 nph)",
  lastfort:
    "neosprout Last Second Structure (45d 2h ago): • nether: 3:18 • bastion: 3:30 • fortress: 12:47 • https://is.gd/example",
  viewerSession:
    "Skaj1 Session Stats (3h18m, 21h ago): • nethers: 22 (1:42 avg, 6.65 nph, 2241 rpe) • first structures: 7 (2:35 avg) • second structures: 2 (5:36 avg) • first portals: 2 (7:11 avg) • strongholds: 1 (9:09 avg) • https://is.gd/example",
  viewerElo:
    "🇵🇱 Skaj1 Elo: 1406 (1444 Peak) • Emerald III (#419) • W/L 4/8 (33.3%) • 18 Matches • 7:51 pb (8:31 avg) • 27.8% FF Rate • https://is.gd/example",
  viewerToday: "#419 Skaj1 12h Ranked Stats • Elo: 1406 (-21) • W/L 4/5 (44.4%) • 8:31.8 avg • 20.0% FF Rate",
};
