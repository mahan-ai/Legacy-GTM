/* eslint-disable */
/**
 * Generated `api` utility.
 *
 * THIS CODE IS AUTOMATICALLY GENERATED.
 *
 * To regenerate, run `npx convex dev`.
 * @module
 */

import type * as alerts from "../alerts.js";
import type * as attio from "../attio.js";
import type * as control from "../control.js";
import type * as crons from "../crons.js";
import type * as detect from "../detect.js";
import type * as errors from "../errors.js";
import type * as events from "../events.js";
import type * as fakeUnipile from "../fakeUnipile.js";
import type * as governor from "../governor.js";
import type * as http from "../http.js";
import type * as ops from "../ops.js";
import type * as orders from "../orders.js";
import type * as pacing from "../pacing.js";
import type * as plan from "../plan.js";
import type * as poll from "../poll.js";
import type * as reasons from "../reasons.js";
import type * as reconcile from "../reconcile.js";
import type * as report from "../report.js";
import type * as seats from "../seats.js";
import type * as send from "../send.js";
import type * as sequence from "../sequence.js";
import type * as suppression from "../suppression.js";
import type * as sweep from "../sweep.js";
import type * as tick from "../tick.js";
import type * as timezones from "../timezones.js";
import type * as unipile from "../unipile.js";

import type {
  ApiFromModules,
  FilterApi,
  FunctionReference,
} from "convex/server";

declare const fullApi: ApiFromModules<{
  alerts: typeof alerts;
  attio: typeof attio;
  control: typeof control;
  crons: typeof crons;
  detect: typeof detect;
  errors: typeof errors;
  events: typeof events;
  fakeUnipile: typeof fakeUnipile;
  governor: typeof governor;
  http: typeof http;
  ops: typeof ops;
  orders: typeof orders;
  pacing: typeof pacing;
  plan: typeof plan;
  poll: typeof poll;
  reasons: typeof reasons;
  reconcile: typeof reconcile;
  report: typeof report;
  seats: typeof seats;
  send: typeof send;
  sequence: typeof sequence;
  suppression: typeof suppression;
  sweep: typeof sweep;
  tick: typeof tick;
  timezones: typeof timezones;
  unipile: typeof unipile;
}>;

/**
 * A utility for referencing Convex functions in your app's public API.
 *
 * Usage:
 * ```js
 * const myFunctionReference = api.myModule.myFunction;
 * ```
 */
export declare const api: FilterApi<
  typeof fullApi,
  FunctionReference<any, "public">
>;

/**
 * A utility for referencing Convex functions in your app's internal API.
 *
 * Usage:
 * ```js
 * const myFunctionReference = internal.myModule.myFunction;
 * ```
 */
export declare const internal: FilterApi<
  typeof fullApi,
  FunctionReference<any, "internal">
>;

export declare const components: {};
