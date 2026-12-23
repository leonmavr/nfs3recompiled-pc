#!/usr/bin/env node
/**
 * CLI wrapper around /home/leo/dev/tile-generator/src/engine/pbrGenerator.js
 * Bakes Height/Depth, Normal (OpenGL +Y), and Ambient Occlusion maps from a
 * raw RGBA input buffer, plus optional directional relief + AO baking directly
 * into a pre-shaded diffuse RGBA output.
 *
 * Usage:
 *   node tools/bake_tile_depth.mjs <width> <height> <in.rgba> <out_prefix> [preset_json]
 * Outputs:
 *   <out_prefix>.albedo.rgba
 *   <out_prefix>.height.rgba
 *   <out_prefix>.normal.rgba
 *   <out_prefix>.ao.rgba
 */
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';

// Polyfill ImageData for Node.js so pbrGenerator.js runs untouched.
if (typeof globalThis.ImageData === 'undefined') {
  globalThis.ImageData = class ImageData {
    constructor(data, width, height) {
      this.data = data instanceof Uint8ClampedArray ? data : new Uint8ClampedArray(data);
      this.width = width;
      this.height = height;
    }
  };
}

const TILE_GEN_BASE = '/home/leo/dev/tile-generator/src';
const { generatePBRMaps } = await import(pathToFileURL(`${TILE_GEN_BASE}/engine/pbrGenerator.js`).href);
const { DEFAULT_PARAMS } = await import(pathToFileURL(`${TILE_GEN_BASE}/presets/materialPresets.js`).href);

const [, , wArg, hArg, inPath, outPrefix, paramsArg] = process.argv;
if (!wArg || !hArg || !inPath || !outPrefix) {
  console.error('Usage: node tools/bake_tile_depth.mjs <w> <h> <in.rgba> <out_prefix> [params_json]');
  process.exit(1);
}

const w = parseInt(wArg, 10);
const h = parseInt(hArg, 10);
const raw = fs.readFileSync(inPath);
if (raw.length !== w * h * 4) {
  throw new Error(`Expected ${w * h * 4} bytes in ${inPath}, got ${raw.length}`);
}

const overrides = paramsArg ? JSON.parse(paramsArg) : {};
const params = { ...DEFAULT_PARAMS, ...overrides };
const baseImg = new globalThis.ImageData(new Uint8ClampedArray(raw.buffer, raw.byteOffset, raw.length), w, h);
const maps = generatePBRMaps(baseImg, params);

fs.writeFileSync(`${outPrefix}.albedo.rgba`, Buffer.from(maps.albedo.data));
fs.writeFileSync(`${outPrefix}.height.rgba`, Buffer.from(maps.height.data));
fs.writeFileSync(`${outPrefix}.normal.rgba`, Buffer.from(maps.normal.data));
fs.writeFileSync(`${outPrefix}.ao.rgba`, Buffer.from(maps.ao.data));
console.log(`[TILE-GEN] baked ${w}x${h} -> ${outPrefix}.{albedo,height,normal,ao}.rgba`);
