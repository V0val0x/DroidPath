import assert from "node:assert/strict";
import test from "node:test";

import { fitViewBox, isFitShortcut } from "../src/graph-view.ts";
import {
  computeVideoRect,
  deviceToStagePoint,
  orientDisplayDimensions,
  stageToNormalizedDevice,
} from "../src/hud-overlay.ts";
import { IDLE_ROUTE, reduceRoute, routeEdgeState } from "../src/route-highlight.ts";
import type { MacroExecutionEvent } from "../src/types.ts";
import {
  buildAvccDescription,
  packAvccFrame,
  parseH264AnnexBPacket,
  splitAnnexBNalUnits,
} from "../src/webcodecs-player.ts";

test("splitAnnexBNalUnits handles 3-byte and 4-byte Annex-B start codes", () => {
  const buf = new Uint8Array([
    0x00, 0x00, 0x00, 0x01, 0x67, 0x42, 0xe0, 0x1e, // SPS (type 7)
    0x00, 0x00, 0x01, 0x68, 0xce, 0x38, 0x80,       // PPS (type 8)
    0x00, 0x00, 0x00, 0x01, 0x65, 0x88, 0x84,       // IDR (type 5)
  ]);
  const nals = splitAnnexBNalUnits(buf);
  assert.equal(nals.length, 3);
  assert.equal(nals[0][0] & 0x1f, 7);
  assert.equal(nals[1][0] & 0x1f, 8);
  assert.equal(nals[2][0] & 0x1f, 5);
  assert.deepEqual(Array.from(nals[0]), [0x67, 0x42, 0xe0, 0x1e]);
});

test("buildAvccDescription produces valid avcC box and avc1 codec string", () => {
  const sps = new Uint8Array([0x67, 0x64, 0x00, 0x2a, 0xac, 0xd9]);
  const pps = new Uint8Array([0x68, 0xeb, 0xe3, 0xcb]);
  const { codec, description } = buildAvccDescription(sps, pps);

  assert.equal(codec, "avc1.64002A");
  assert.equal(description[0], 1);    // configurationVersion
  assert.equal(description[1], 0x64); // profile
  assert.equal(description[2], 0x00); // compat
  assert.equal(description[3], 0x2a); // level
  assert.equal(description[4], 0xff); // 4-byte length prefix
  assert.equal(description[5], 0xe1); // 1 SPS
  assert.equal((description[6] << 8) | description[7], sps.length);
  const ppsCountIdx = 8 + sps.length;
  assert.equal(description[ppsCountIdx], 1);
  assert.equal((description[ppsCountIdx + 1] << 8) | description[ppsCountIdx + 2], pps.length);
});

test("packAvccFrame prefixes each NAL unit with 4-byte big-endian length", () => {
  const nal1 = new Uint8Array([0x65, 0xaa, 0xbb]);
  const nal2 = new Uint8Array([0x06, 0x11]);
  const packed = packAvccFrame([nal1, nal2]);
  assert.equal(packed.length, 4 + 3 + 4 + 2);
  const view = new DataView(packed.buffer);
  assert.equal(view.getUint32(0, false), 3);
  assert.equal(packed[4], 0x65);
  assert.equal(view.getUint32(7, false), 2);
  assert.equal(packed[11], 0x06);
});

test("HUD aspect-fit coordinate mapper accurately round-trips letterboxed video space", () => {
  // Portrait 1080x2400 phone inside wide 1000x800 stage -> pillarboxed horizontally
  const vRect = computeVideoRect(1000, 800, 1080, 2400);
  assert.equal(vRect.height, 800);
  assert.equal(Math.round(vRect.width), 360);
  assert.equal(Math.round(vRect.x), 320);

  const stagePt = deviceToStagePoint(540, 1200, 1000, 800, 1080, 2400);
  assert.equal(Math.round(stagePt.x), 500);
  assert.equal(Math.round(stagePt.y), 400);

  const back = stageToNormalizedDevice(
    stagePt.x + 10,
    stagePt.y + 20,
    { left: 10, top: 20, width: 1000, height: 800 } as DOMRect,
    1080,
    2400
  );
  assert.equal(back.inside, true);
  assert.ok(Math.abs(back.normX - 0.5) < 0.001);
  assert.ok(Math.abs(back.normY - 0.5) < 0.001);

  // Outside letterbox margin -> inside = false
  const outside = stageToNormalizedDevice(
    50,
    400,
    { left: 0, top: 0, width: 1000, height: 800 } as DOMRect,
    1080,
    2400
  );
  assert.equal(outside.inside, false);
});

test("orientDisplayDimensions and parseH264AnnexBPacket handle rotation and SEI/VCL filtering", () => {
  // Portrait downscaled video preserves portrait physical display dimensions
  assert.deepEqual(orientDisplayDimensions(1080, 2424, 576, 1280), {
    width: 1080,
    height: 2424,
  });
  // Landscape rotated video flips physical display dimensions
  assert.deepEqual(orientDisplayDimensions(1080, 2424, 1280, 576), {
    width: 2424,
    height: 1080,
  });

  // SEI-only packet (NAL type 6) has hasVclSlice = false so VideoDecoder isn't fed non-VCL chunks
  const seiOnly = parseH264AnnexBPacket(new Uint8Array([0x00, 0x00, 0x00, 0x01, 0x06, 0x05, 0x01]));
  assert.equal(seiOnly.hasVclSlice, false);
  assert.equal(seiOnly.sliceNals.length, 1);

  // SPS + PPS + IDR (types 7, 8, 5) extracts parameter sets and marks hasIdr + hasVclSlice
  const idrPacket = parseH264AnnexBPacket(
    new Uint8Array([
      0x00, 0x00, 0x00, 0x01, 0x67, 0x42, 0xe0, 0x1e,
      0x00, 0x00, 0x00, 0x01, 0x68, 0xce, 0x38, 0x80,
      0x00, 0x00, 0x00, 0x01, 0x65, 0x88, 0x84,
    ])
  );
  assert.ok(idrPacket.sps);
  assert.ok(idrPacket.pps);
  assert.equal(idrPacket.hasIdr, true);
  assert.equal(idrPacket.hasVclSlice, true);
  assert.equal(idrPacket.sliceNals.length, 1);
});

test("route highlight follows a run from plan to arrival", () => {
  const settled = (stepIndex: number, edgeId: string): MacroExecutionEvent => ({
    type: "stepSettled",
    stepIndex,
    totalSteps: 2,
    report: {
      stepIndex,
      edgeId,
      actionSignature: "tap:x",
      targetHash: 1,
      elapsedMs: 5,
      matchedByExactHash: true,
      wasSkipped: false,
    },
  });
  const action = { kind: "tap", targetDescription: "x", timestamp: "" } as const;
  const states = (route: typeof IDLE_ROUTE) => ["a", "b", "z"].map((id) => routeEdgeState(route, id));

  let route = reduceRoute(IDLE_ROUTE, { type: "pathComputed", totalSteps: 2, edgeIds: ["a", "b"] });
  assert.deepEqual(states(route), ["planned", "planned", null]);
  route = reduceRoute(route, { type: "willExecuteAction", stepIndex: 0, totalSteps: 2, action });
  assert.deepEqual(states(route), ["active", "planned", null]);
  route = reduceRoute(route, settled(0, "a"));
  assert.deepEqual(states(route), ["done", "planned", null]);

  const failed = reduceRoute(
    reduceRoute(route, { type: "willExecuteAction", stepIndex: 1, totalSteps: 2, action }),
    { type: "failed", message: "lost" }
  );
  assert.deepEqual(states(failed), ["done", "failed", null]);

  route = reduceRoute(route, settled(1, "b"));
  assert.deepEqual(states(route), ["done", "done", null]);

  // A new route replaces the old one; a core without edgeIds lights up step by step.
  route = reduceRoute(route, { type: "pathComputed", totalSteps: 1 });
  assert.deepEqual(states(route), [null, null, null]);
  assert.deepEqual(states(reduceRoute(route, settled(0, "z"))), [null, null, "done"]);
});

test("fitViewBox contains every point, keeps the viewport aspect and centres", () => {
  const fallback = { x: 0, y: 0, width: 420, height: 280 };
  const pts = [{ x: 48, y: 34 }, { x: 372, y: 246 }, { x: 200, y: 140 }];
  const box = fitViewBox(pts, { width: 800, height: 400 }, fallback);
  assert.ok(Math.abs(box.width / box.height - 2) < 1e-9);
  for (const p of pts) {
    assert.ok(p.x > box.x && p.x < box.x + box.width);
    assert.ok(p.y > box.y && p.y < box.y + box.height);
  }
  assert.ok(Math.abs(box.x + box.width / 2 - 210) < 1e-9);
});

test("fitViewBox returns the fallback for an empty graph or zero viewport", () => {
  const fallback = { x: 0, y: 0, width: 420, height: 280 };
  assert.deepEqual(fitViewBox([], { width: 800, height: 400 }, fallback), fallback);
  assert.deepEqual(fitViewBox([{ x: 1, y: 1 }], { width: 0, height: 0 }, fallback), fallback);
});

test("fitViewBox handles a single node", () => {
  const fallback = { x: 0, y: 0, width: 420, height: 280 };
  const box = fitViewBox([{ x: 210, y: 140 }], { width: 420, height: 280 }, fallback);
  assert.ok(box.width > 0 && box.height > 0);
  assert.ok(210 > box.x && 210 < box.x + box.width);
});

test("isFitShortcut accepts bare F and ignores inputs, editables and modifiers", () => {
  const base = { key: "f", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false };
  assert.equal(isFitShortcut({ ...base, target: { tagName: "DIV" } }), true);
  assert.equal(isFitShortcut({ ...base, key: "F", target: null }), true);
  assert.equal(isFitShortcut({ ...base, target: { tagName: "INPUT" } }), false);
  assert.equal(isFitShortcut({ ...base, target: { tagName: "textarea" } }), false);
  assert.equal(isFitShortcut({ ...base, target: { tagName: "DIV", isContentEditable: true } }), false);
  assert.equal(isFitShortcut({ ...base, metaKey: true, target: { tagName: "DIV" } }), false);
  assert.equal(isFitShortcut({ ...base, ctrlKey: true, target: { tagName: "DIV" } }), false);
  assert.equal(isFitShortcut({ ...base, altKey: true, target: { tagName: "DIV" } }), false);
  assert.equal(isFitShortcut({ ...base, key: "g", target: { tagName: "DIV" } }), false);
});

test("fitViewBox ignores non-finite points and falls back for non-finite input", () => {
  const fallback = { x: 0, y: 0, width: 420, height: 280 };
  const vp = { width: 400, height: 400 };
  assert.deepEqual(fitViewBox([{ x: NaN, y: 1 }, { x: 1, y: Infinity }], vp, fallback), fallback);
  assert.deepEqual(fitViewBox([{ x: 1, y: 1 }], { width: NaN, height: 100 }, fallback), fallback);
  assert.deepEqual(fitViewBox([{ x: 1, y: 1 }], { width: 100, height: Infinity }, fallback), fallback);
  const mixed = fitViewBox([{ x: NaN, y: 0 }, { x: 100, y: 100 }], vp, fallback);
  assert.deepEqual(mixed, fitViewBox([{ x: 100, y: 100 }], vp, fallback));
  assert.ok(Number.isFinite(mixed.x) && Number.isFinite(mixed.width));
});

test("fitViewBox widens a tall viewport and applies margin and node extent", () => {
  const fallback = { x: 0, y: 0, width: 420, height: 280 };
  // Content 100x100 -> extent 15+16 each side, +14 label below: 162 wide, 176 tall.
  const pts = [{ x: 0, y: 0 }, { x: 100, y: 100 }];
  const square = fitViewBox(pts, { width: 100, height: 100 }, fallback);
  assert.equal(square.width, 176);
  assert.equal(square.height, 176);
  assert.equal(square.x, -38);
  // Tall viewport (aspect 0.5): the content is wider than that, so the height grows to match.
  const tall = fitViewBox(pts, { width: 100, height: 200 }, fallback);
  assert.equal(tall.width, 162);
  assert.equal(tall.height, 324);
  assert.equal(tall.x, -31);
  assert.equal(tall.y + tall.height / 2, (-31 + 145) / 2);
  const noMargin = fitViewBox(pts, { width: 130, height: 144 }, fallback, 0);
  assert.equal(noMargin.width, 130);
  assert.equal(noMargin.height, 144);
  assert.equal(noMargin.x, -15);
});
