// A tiny fake DOM, just enough for _theme.js and app.js.
//
// It is not a browser: it records attribute changes, class changes, storage
// writes and event listeners, so a test can state exactly what the scripts
// did. Real-browser behaviour is checked by hand (see the MQ5 notes).

export class FakeElement {
  constructor(tag = "div", attrs = {}) {
    this.tagName = tag.toUpperCase();
    this.attrs = { ...attrs };
    this.classes = new Set((attrs.class || "").split(/\s+/).filter(Boolean));
    this.children = [];
    this.parentNode = null;
    this.listeners = {};
    this.open = false;
    this.checked = false;
    this.focused = false;
    this.form = null;
    this.name = attrs.name;
    this.value = attrs.value;
    this.type = attrs.type;
    const self = this;
    this.classList = {
      add: (c) => self.classes.add(c),
      remove: (c) => self.classes.delete(c),
      contains: (c) => self.classes.has(c),
    };
  }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return Object.hasOwn(this.attrs, k) ? this.attrs[k] : null; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type) { for (const fn of this.listeners[type] || []) fn({ type, target: this }); }
  append(child) { child.parentNode = this; this.children.push(child); return child; }
  contains(node) {
    for (let n = node; n; n = n.parentNode) if (n === this) return true;
    return false;
  }
  querySelector(sel) { return (this.queries?.[sel] || [])[0] || null; }
  focus() { this.focused = true; }
}

export class FakeDocument {
  constructor(root = new FakeElement("html")) {
    this.documentElement = root;
    this.listeners = {};
    this.queries = {};
    this.readyState = "complete";
  }
  addEventListener(type, fn, capture = false) {
    (this.listeners[type] ||= []).push({ fn, capture });
  }
  querySelectorAll(sel) { return this.queries[sel] || []; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  // Dispatch like a browser: target first, then listeners on the document.
  dispatch(type, event) {
    const e = { type, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...event };
    for (const { fn } of this.listeners[type] || []) fn(e);
    return e;
  }
}

// A localStorage that records writes, optionally throwing like private mode.
export function makeStorage(initial = {}, { throws = false } = {}) {
  const data = { ...initial };
  const writes = [];
  return {
    data,
    writes,
    getItem(k) {
      if (throws) throw new Error("denied");
      return Object.hasOwn(data, k) ? data[k] : null;
    },
    setItem(k, v) {
      if (throws) throw new Error("denied");
      writes.push([k, String(v)]);
      data[k] = String(v);
    },
  };
}
