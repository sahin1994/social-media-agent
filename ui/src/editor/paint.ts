/** Colors the sentences and keeps room for the cards. It never changes the text. */
import { type EditorState, Plugin, PluginKey } from "@tiptap/pm/state";
import { Decoration, DecorationSet } from "@tiptap/pm/view";
import type { Claim } from "../api";
import { toText } from "./document";
import { type Marked, mark } from "./sentences";

export interface Room {
  key: string;
  sentence: number;
  height: number;
}

interface Paint {
  claims: Claim[];
  rooms: Room[];
}

interface Painted extends Paint {
  text: string;
  marked: Marked[];
  here: number[]; // the sentences with the cursor or the selection
  shown: DecorationSet;
}

const COLORS = {
  Supported: "supported",
  "Doesn't match": "wrong",
  "Not found": "missing",
  "Couldn't check": "unsure",
  "Your words": "yours",
} as const;

export function colorOf(claim: Claim | undefined): string {
  if (!claim) return "changed";
  if (claim.kind === "other") return "plain";
  return claim.result ? COLORS[claim.result] : "checking";
}

const key = new PluginKey<Painted>("paint");

export const painted = (state: EditorState): Painted => key.getState(state)!;
export const repaint = (state: EditorState, paint: Partial<Paint>) => state.tr.setMeta(key, paint).setMeta("addToHistory", false);

/** `first` gives what is known when the text is opened. */
export const paint = (first: () => Claim[]) =>
  new Plugin<Painted>({
    key,
    state: {
      init: (_, state) => draw(state, { claims: first(), rooms: [] }),
      apply(tr, old, _, state) {
        const change = tr.getMeta(key) as Partial<Paint> | undefined;
        if (!change && !tr.docChanged && !tr.selectionSet) return old;
        return draw(state, { claims: old.claims, rooms: old.rooms, ...change }, tr.docChanged || change ? undefined : old);
      },
    },
    props: { decorations: (state) => painted(state).shown },
  });

function draw(state: EditorState, { claims, rooms }: Paint, same?: Painted): Painted {
  const text = same?.text ?? toText(state.doc);
  const marked = same?.marked ?? mark(text, claims);
  const { from, to } = state.selection;
  const here = marked.flatMap((s, i) => (from === to ? s.from + 1 <= from && from <= s.to + 1 : s.from + 1 < to && from < s.to + 1) ? [i] : []);
  // Between two sentences without a space both would match
  if (from === to && here.length > 1) here.shift();
  const colors = marked.map((s, i) =>
    Decoration.inline(s.from + 1, s.to + 1, {
      class: `claim ${colorOf(claims[s.claim])}${here.includes(i) ? " here" : ""}`,
      "data-sentence": String(i),
    }),
  );
  const spaces = rooms.filter((r) => marked[r.sentence]).map((room) =>
    Decoration.widget(state.doc.resolve(marked[room.sentence]!.to + 1).after(1), () => space(room), {
      key: `${room.key} ${room.height}`, side: -1, ignoreSelection: true,
    }),
  );
  return { claims, rooms, text, marked, here, shown: DecorationSet.create(state.doc, [...colors, ...spaces]) };
}

function space({ key, height }: Room): HTMLElement {
  const element = document.createElement("div");
  element.dataset.room = key;
  element.style.height = `${height}px`;
  return element;
}
