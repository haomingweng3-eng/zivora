!function(t){try{var e="undefined"!=typeof window?window:"undefined"!=typeof global?global:"undefined"!=typeof globalThis?globalThis:"undefined"!=typeof self?self:{},n="Error\n    at "+t+":1:1";e._sentryDebugIds=e._sentryDebugIds||{},e._sentryDebugIds[n]="8f26377d-6cae-41a0-9757-28930ffb9103",e._sentryDebugIdIdentifier="sentry-dbid-8f26377d-6cae-41a0-9757-28930ffb9103"}catch(e){}}(import.meta.url);
import{$x as e,$y as t,Kr as n,Kx as r,Wr as i,Xb as a,Zy as o,ab as s,ay as c,iy as l,ln as u,nb as d,rb as f}from"./index.eager-common-DkzlrObW.js";import{a as p,d as m}from"./chunk-visualization-document-D8QVkHWg.js";import{ac as h,dm as g,fm as _,mm as v,nc as y,pm as b,uc as x,um as S,xL as C}from"./index.eager-platform-CHgfojr3.js";import{t as w}from"./chunk-html-preview-url-wYert2TE.js";var T=[`grokbot:`,`sand:`],E=`https://cursor.com/grok-bot/link/v1/`,D=[`agent`,`bot-template`,`marketplace`,`plugin/add`,`plugin/native`,`referral`,`settings`],O=[`RTCPeerConnection`,`webkitRTCPeerConnection`,`mozRTCPeerConnection`,`RTCPeerConnectionIceEvent`,`RTCPeerConnectionIceErrorEvent`,`RTCDataChannel`,`RTCDataChannelEvent`,`RTCSessionDescription`,`RTCIceCandidate`,`RTCIceTransport`,`RTCDtlsTransport`,`RTCSctpTransport`,`RTCRtpSender`,`RTCRtpReceiver`,`RTCRtpTransceiver`,`RTCCertificate`,`RTCEncodedAudioFrame`,`RTCEncodedVideoFrame`,`RTCRtpScriptTransform`];function k(e){let t=JSON.stringify(e);return t===void 0?`undefined`:t.replace(/[<>&\u2028\u2029]/g,e=>{switch(e){case`<`:return`\\u003c`;case`>`:return`\\u003e`;case`&`:return`\\u0026`;case`\u2028`:return`\\u2028`;case`\u2029`:return`\\u2029`;default:return e}})}var A=Object.freeze([`link`,`iframe`,`frame`,`frameset`,`object`,`embed`,`portal`,`fencedframe`]);function j(){return`(function() {
    "use strict";
    var names = ${k(O)};
    var gone = { value: undefined, writable: false, configurable: false, enumerable: false };
    for (var i = 0; i < names.length; i++) {
      try { Object.defineProperty(window, names[i], gone); } catch (e) {}
    }
    try { Object.defineProperty(window, "XSLTProcessor", gone); } catch (e) {}

    var apply = Reflect.apply;
    var defineProperty = Object.defineProperty;
    var getOwnPropertyDescriptor = Object.getOwnPropertyDescriptor;
    var freeze = Object.freeze;
    var create = Object.create;
    var NativeObject = Object;
    var NativeString = String;
    var NativeError = Error;
    var stringToLowerCase = String.prototype.toLowerCase;
    var stringCharCodeAt = String.prototype.charCodeAt;
    var stringIndexOf = String.prototype.indexOf;
    var stringLastIndexOf = String.prototype.lastIndexOf;
    var stringSlice = String.prototype.slice;

    function proto(name) {
      var ctor = window[name];
      return typeof ctor === "function" && ctor.prototype ? ctor.prototype : null;
    }
    function descriptorOf(target, name) {
      if (!target) return undefined;
      try { return getOwnPropertyDescriptor(target, name); } catch (e) { return undefined; }
    }
    function getterOf(target, name) {
      var existing = descriptorOf(target, name);
      return existing && typeof existing.get === "function" ? existing.get : null;
    }
    function methodOf(target, name) {
      var existing = descriptorOf(target, name);
      return existing && typeof existing.value === "function" ? existing.value : null;
    }
    function read(getter, self) {
      if (!getter) return undefined;
      try { return apply(getter, self, []); } catch (e) { return undefined; }
    }
    function invoke(method, self, args) {
      if (!method) return undefined;
      try { return apply(method, self, args); } catch (e) { return undefined; }
    }
    function lower(text) {
      return apply(stringToLowerCase, text, []);
    }
    function isObject(value) {
      return NativeObject(value) === value;
    }
    function given(args, index) {
      return index < args.length ? args[index] : undefined;
    }

    var nodeProto = proto("Node");
    var elementProto = proto("Element");
    var attrProto = proto("Attr");
    var characterDataProto = proto("CharacterData");
    var documentTypeProto = proto("DocumentType");
    var documentProto = proto("Document");
    var fragmentProto = proto("DocumentFragment");
    var shadowProto = proto("ShadowRoot");
    var rangeProto = proto("Range");
    var linkProto = proto("HTMLLinkElement");
    var getNodeType = getterOf(nodeProto, "nodeType");
    var getLocalName = getterOf(elementProto, "localName");
    var getAttrLocalName = getterOf(attrProto, "localName");
    var getAttrOwner = getterOf(attrProto, "ownerElement");
    var getListLength = getterOf(proto("NodeList"), "length");
    var listItem = methodOf(proto("NodeList"), "item");
    var getRecordTarget = getterOf(proto("MutationRecord"), "target");
    var getRecordAdded = getterOf(proto("MutationRecord"), "addedNodes");
    var elementQuery = methodOf(elementProto, "querySelectorAll");
    var fragmentQuery = methodOf(fragmentProto, "querySelectorAll");
    var documentQuery = methodOf(documentProto, "querySelectorAll");
    var getTemplateContent = getterOf(proto("HTMLTemplateElement"), "content");
    var getParentNode = getterOf(nodeProto, "parentNode");
    var getInstructionTarget = getterOf(proto("ProcessingInstruction"), "target");
    var getOwnerDocument = getterOf(nodeProto, "ownerDocument");
    var createTreeWalker = methodOf(documentProto, "createTreeWalker");
    var walkerNext = methodOf(proto("TreeWalker"), "nextNode");
    var SHOW_INSTRUCTIONS = 64;
    var elementRemove = methodOf(elementProto, "remove");
    var characterDataRemove = methodOf(characterDataProto, "remove");

    var forbiddenNames = ${k(A)};
    var FORBIDDEN = create(null);
    for (var f = 0; f < forbiddenNames.length; f++) FORBIDDEN[forbiddenNames[f]] = true;
    var FORBIDDEN_SELECTOR = forbiddenNames.join(",");
    var LINK_ATTRS = create(null);
    LINK_ATTRS.rel = true;
    LINK_ATTRS.href = true;
    LINK_ATTRS.imagesrcset = true;
    LINK_ATTRS.imagesizes = true;

    function isForbiddenName(name) {
      return typeof name === "string" && FORBIDDEN[lower(name)] === true;
    }
    function isElement(node) {
      return read(getNodeType, node) === 1;
    }
    function isForbiddenElement(node) {
      return isElement(node) && isForbiddenName(read(getLocalName, node));
    }
    function isLinkElement(node) {
      return isElement(node) && lower(read(getLocalName, node) || "") === "link";
    }
    function isStylesheetInstruction(node) {
      return apply(getInstructionTarget, node, []) === "xml-stylesheet";
    }
    function isTemplateElement(node) {
      return isElement(node) && lower(read(getLocalName, node) || "") === "template";
    }
    // Removes every stylesheet instruction under the root (an element, fragment
    // or document), template contents included; true when the root could be
    // walked. A native walker over processing instructions alone finds them,
    // so an insertion costs no script per node, and the instructions are
    // removed after the walk, in an object no prototype setter can reach.
    // A TreeWalker, not a NodeIterator: a document keeps each NodeIterator
    // until garbage collection and updates every one on each node removal,
    // so one per insertion makes removals slower with every insertion.
    function removeStylesheetInstructions(root, query) {
      var walk;
      try {
        walk = apply(createTreeWalker, read(getOwnerDocument, root) || root, [root, SHOW_INSTRUCTIONS]);
      } catch (e) { return false; }
      var held = create(null);
      var count = 0;
      var node;
      while ((node = invoke(walkerNext, walk, []))) {
        if (isStylesheetInstruction(node)) held[count++] = node;
      }
      for (var i = 0; i < count; i++) invoke(characterDataRemove, held[i], []);
      var templates;
      try { templates = apply(query, root, ["template"]); } catch (e) { return false; }
      var found = read(getListLength, templates);
      if (typeof found !== "number") return false;
      for (var t = -1; t < found; t++) {
        var template = t === -1 ? root : invoke(listItem, templates, [t]);
        if (!isTemplateElement(template)) continue;
        var content = read(getTemplateContent, template);
        if (isObject(content) && !removeStylesheetInstructions(content, fragmentQuery)) return false;
      }
      return true;
    }
    // Removes every forbidden element under the root; true when none is left.
    function removeForbidden(root, query) {
      var found;
      try { found = apply(query, root, [FORBIDDEN_SELECTOR]); } catch (e) { return false; }
      var count = read(getListLength, found);
      if (typeof count !== "number") return false;
      for (var i = count - 1; i >= 0; i--) {
        var node = invoke(listItem, found, [i]);
        if (node) invoke(elementRemove, node, []);
      }
      if (count === 0) return true;
      try { found = apply(query, root, [FORBIDDEN_SELECTOR]); } catch (e) { return false; }
      return read(getListLength, found) === 0;
    }
    // Before a node is inserted: true when the node itself must not be
    // inserted, which is when it is a forbidden element, or when its forbidden
    // descendants could not all be removed first (the native call then sees
    // only what this check could read). Other nodes are inserted without
    // their forbidden descendants.
    function withholdNode(node) {
      var type = apply(getNodeType, node, []);
      var query;
      if (type === 1) {
        if (isForbiddenName(apply(getLocalName, node, []))) return true;
        query = elementQuery;
      } else if (type === 7) {
        return isStylesheetInstruction(node);
      } else if (type === 11) {
        query = fragmentQuery;
      } else if (type === 9) {
        query = documentQuery;
      } else {
        return false;
      }
      return !removeStylesheetInstructions(node, query) || !removeForbidden(node, query);
    }
    // A tag is "<", an optional prefix and colon, the name, then whitespace,
    // "/", ">" or the end of the text. The HTML parser ignores the prefix and
    // makes an unknown element; the XML parsers resolve it to the name.
    function markupHoldsForbidden(text) {
      var length = text.length;
      var at = apply(stringIndexOf, text, ["<", 0]);
      while (at !== -1) {
        var start = at + 1;
        var end = start;
        while (end < length) {
          var code = apply(stringCharCodeAt, text, [end]);
          if (code === 9 || code === 10 || code === 12 || code === 13 || code === 32 || code === 47 || code === 62) break;
          end++;
        }
        var name = apply(stringSlice, text, [start, end]);
        var colon = apply(stringLastIndexOf, name, [":"]);
        if (colon !== -1) name = apply(stringSlice, name, [colon + 1]);
        if (isForbiddenName(name)) return true;
        at = apply(stringIndexOf, text, ["<", start]);
      }
      return false;
    }
    // The XML fragment parser behind the markup sinks of an XML document makes
    // a processing instruction from this, and the parsers refuse any other
    // spelling of one; the HTML parser makes a comment, which costs nothing.
    function markupHoldsStylesheetInstruction(text) {
      return apply(stringIndexOf, lower(text), ["<?xml-stylesheet"]) !== -1;
    }
    function refuse() {
      throw new NativeError("Canvas frames do not allow <link>, <iframe>, <frame>, <object> or <embed> elements.");
    }
    function refuseStylesheetInstruction() {
      throw new NativeError("Canvas frames do not allow xml-stylesheet processing instructions.");
    }
    function refuseShadowRootMarkup(text) {
      if (apply(stringIndexOf, lower(text), ["shadowrootmode"]) === -1) return;
      throw new NativeError("Canvas frames do not allow declarative shadow roots.");
    }
    // DOM sinks stringify whatever they are given, so an object's toString may
    // answer one thing to a check and another to the native call. Stringify an
    // object once here and hand the native call that same string. Primitives
    // other than strings cannot spell markup or an attribute name, so they keep
    // the native conversion (null still means the empty string where it does).
    function coerceStringArg(args, index) {
      var value = given(args, index);
      if (typeof value === "string") return value;
      if (!isObject(value)) return undefined;
      var text = NativeString(value);
      args[index] = text;
      return text;
    }
    function define(target, name, descriptor) {
      if (!target) return;
      try {
        descriptor.configurable = false;
        defineProperty(target, name, descriptor);
      } catch (e) {}
    }
    // A guard answers "run", "drop" (answer undefined, call nothing) or
    // { result } (answer that, call nothing).
    function wrapMethod(target, name, guard) {
      var original = methodOf(target, name);
      if (!original) return;
      define(target, name, {
        writable: false,
        enumerable: false,
        value: function() {
          var verdict = guard(this, arguments);
          if (verdict === "run") return apply(original, this, arguments);
          if (verdict === "drop") return undefined;
          return verdict.result;
        }
      });
    }
    function deadProperty(target, name) {
      var existing = descriptorOf(target, name);
      if (!existing) return;
      define(target, name, {
        enumerable: !!existing.enumerable,
        get: function() { return undefined; },
        set: function() {}
      });
    }
    function refuseMarkup(target, name, markupIndex, attachesShadowRoots) {
      var existing = descriptorOf(target, name);
      if (!existing) return;
      function check(text) {
        if (text === undefined) return;
        if (markupHoldsForbidden(text)) refuse();
        if (markupHoldsStylesheetInstruction(text)) refuseStylesheetInstruction();
        if (attachesShadowRoots) refuseShadowRootMarkup(text);
      }
      if (typeof existing.value === "function") {
        var index = markupIndex || 0;
        wrapMethod(target, name, function(self, args) {
          check(coerceStringArg(args, index));
          return "run";
        });
      } else if (typeof existing.set === "function") {
        var setter = existing.set;
        define(target, name, {
          enumerable: !!existing.enumerable,
          get: existing.get,
          set: function(value) {
            var args = [value];
            check(coerceStringArg(args, 0));
            return apply(setter, this, args);
          }
        });
      }
    }
    function deadMethod(target, name, value) {
      if (!methodOf(target, name)) return;
      define(target, name, { writable: false, enumerable: false, value: value });
    }
    function refuseDocumentOpen() {
      throw new NativeError("Canvas frames do not allow document.open().");
    }

    var linkProps = ["rel", "relList", "href", "imageSrcset", "imageSizes", "as", "crossOrigin", "referrerPolicy"];
    for (var p = 0; p < linkProps.length; p++) deadProperty(linkProto, linkProps[p]);

    function isLinkAttributeName(name) {
      return typeof name === "string" && LINK_ATTRS[lower(name)] === true;
    }
    function dropLinkAttributeNamed(index) {
      return function(self, args) {
        if (!isLinkElement(self)) return "run";
        return isLinkAttributeName(coerceStringArg(args, index)) ? "drop" : "run";
      };
    }
    function dropLinkAttributeNode(self, args) {
      if (!isLinkElement(self)) return "run";
      return isLinkAttributeName(read(getAttrLocalName, given(args, 0))) ? "drop" : "run";
    }
    wrapMethod(elementProto, "setAttribute", dropLinkAttributeNamed(0));
    wrapMethod(elementProto, "setAttributeNS", dropLinkAttributeNamed(1));
    wrapMethod(elementProto, "setAttributeNode", dropLinkAttributeNode);
    wrapMethod(elementProto, "setAttributeNodeNS", dropLinkAttributeNode);
    wrapMethod(elementProto, "toggleAttribute", dropLinkAttributeNamed(0));
    (function() {
      var existing = descriptorOf(elementProto, "attributes");
      var getter = getterOf(elementProto, "attributes");
      if (!getter) return;
      var inert = freeze({ length: 0 });
      define(elementProto, "attributes", {
        enumerable: !!existing.enumerable,
        get: function() { return isLinkElement(this) ? inert : apply(getter, this, []); }
      });
    })();
    function guardAttrValueSetter(target, name) {
      var existing = descriptorOf(target, name);
      if (!existing || typeof existing.set !== "function") return;
      var setter = existing.set;
      define(target, name, {
        enumerable: !!existing.enumerable,
        get: existing.get,
        set: function(value) {
          if (read(getNodeType, this) === 2 && isLinkElement(read(getAttrOwner, this))) return;
          return apply(setter, this, [value]);
        }
      });
    }
    guardAttrValueSetter(attrProto, "value");
    guardAttrValueSetter(nodeProto, "nodeValue");
    guardAttrValueSetter(nodeProto, "textContent");

    refuseMarkup(elementProto, "innerHTML");
    refuseMarkup(elementProto, "outerHTML");
    refuseMarkup(elementProto, "insertAdjacentHTML", 1);
    refuseMarkup(elementProto, "setHTMLUnsafe", 0, true);
    refuseMarkup(elementProto, "setHTML", 0, true);
    deadMethod(elementProto, "streamHTML", refuse);
    deadMethod(elementProto, "streamHTMLUnsafe", refuse);
    refuseMarkup(shadowProto, "innerHTML");
    refuseMarkup(shadowProto, "setHTMLUnsafe", 0, true);
    refuseMarkup(shadowProto, "setHTML", 0, true);
    deadMethod(shadowProto, "streamHTML", refuse);
    deadMethod(shadowProto, "streamHTMLUnsafe", refuse);
    var htmlParents = [elementProto, shadowProto, documentProto, fragmentProto];
    var parentMarkupSinks = [
      "appendHTML", "appendHTMLUnsafe",
      "prependHTML", "prependHTMLUnsafe",
    ];
    var parentStreamSinks = [
      "streamAppendHTML", "streamAppendHTMLUnsafe",
      "streamPrependHTML", "streamPrependHTMLUnsafe",
    ];
    for (var hp = 0; hp < htmlParents.length; hp++) {
      for (var pm = 0; pm < parentMarkupSinks.length; pm++) {
        refuseMarkup(htmlParents[hp], parentMarkupSinks[pm], 0, true);
      }
      for (var ps = 0; ps < parentStreamSinks.length; ps++) {
        deadMethod(htmlParents[hp], parentStreamSinks[ps], refuse);
      }
    }
    var htmlChildren = [elementProto, characterDataProto, documentTypeProto];
    var childMarkupSinks = [
      "afterHTML", "afterHTMLUnsafe",
      "beforeHTML", "beforeHTMLUnsafe",
      "replaceWithHTML", "replaceWithHTMLUnsafe",
    ];
    var childStreamSinks = [
      "streamAfterHTML", "streamAfterHTMLUnsafe",
      "streamBeforeHTML", "streamBeforeHTMLUnsafe",
      "streamReplaceWithHTML", "streamReplaceWithHTMLUnsafe",
    ];
    for (var hc = 0; hc < htmlChildren.length; hc++) {
      for (var cm = 0; cm < childMarkupSinks.length; cm++) {
        refuseMarkup(htmlChildren[hc], childMarkupSinks[cm], 0, true);
      }
      for (var cs = 0; cs < childStreamSinks.length; cs++) {
        deadMethod(htmlChildren[hc], childStreamSinks[cs], refuse);
      }
    }
    refuseMarkup(typeof Document === "function" ? Document : null, "parseHTMLUnsafe", 0, true);
    refuseMarkup(typeof Document === "function" ? Document : null, "parseHTML", 0, true);
    refuseMarkup(rangeProto, "createContextualFragment");
    deadMethod(documentProto, "write", refuse);
    deadMethod(documentProto, "writeln", refuse);
    deadMethod(documentProto, "open", refuseDocumentOpen);
    wrapMethod(documentProto, "execCommand", function(self, args) {
      var command = coerceStringArg(args, 0);
      if (command === undefined || lower(command) !== "inserthtml") return "run";
      var text = coerceStringArg(args, 2);
      if (text !== undefined && markupHoldsForbidden(text)) refuse();
      if (text !== undefined && markupHoldsStylesheetInstruction(text)) refuseStylesheetInstruction();
      return "run";
    });

    // A withheld node is not inserted and the call answers as the spec has it
    // answer about that node (the node itself, null, or nothing), so a canvas
    // that renders one keeps running without it, as it did when the frame's
    // CSP left the element blank.
    function withholdNodeArg(index, answer) {
      return function(self, args) {
        var node = given(args, index);
        if (!isObject(node)) return "run";
        try {
          if (!withholdNode(node)) return "run";
        } catch (e) {
          args[index] = undefined;
          return "run";
        }
        var verdict = create(null);
        verdict.result = answer === "node" ? node : answer;
        return verdict;
      };
    }
    function withholdNodeArgs(self, args) {
      var count = 0;
      for (var i = 0; i < args.length; i++) {
        var value = args[i];
        if (isObject(value)) {
          try {
            if (withholdNode(value)) continue;
          } catch (e) {
            value = NativeString(value);
          }
        }
        args[count++] = value;
      }
      if (count === args.length) return "run";
      if (count === 0) return "drop";
      args.length = count;
      return "run";
    }
    function isWithheldFrom(node, parent) {
      return isForbiddenElement(node) && read(getParentNode, node) !== parent;
    }
    var withholdInserted = withholdNodeArg(0, "node");
    wrapMethod(nodeProto, "appendChild", withholdInserted);
    wrapMethod(nodeProto, "insertBefore", function(self, args) {
      var verdict = withholdInserted(self, args);
      if (verdict === "run" && isWithheldFrom(given(args, 1), self)) args[1] = null;
      return verdict;
    });
    (function() {
      var removeChild = methodOf(nodeProto, "removeChild");
      if (!removeChild) return;
      try {
        defineProperty(nodeProto, "removeChild", {
          writable: true,
          enumerable: true,
          configurable: true,
          value: function(child) {
            if (arguments.length > 0 && isWithheldFrom(child, this)) return child;
            return apply(removeChild, this, arguments);
          }
        });
      } catch (e) {}
    })();
    wrapMethod(nodeProto, "replaceChild", withholdNodeArg(0, undefined));
    var parents = [elementProto, documentProto, fragmentProto];
    for (var pa = 0; pa < parents.length; pa++) {
      wrapMethod(parents[pa], "append", withholdNodeArgs);
      wrapMethod(parents[pa], "prepend", withholdNodeArgs);
      wrapMethod(parents[pa], "replaceChildren", withholdNodeArgs);
      wrapMethod(parents[pa], "moveBefore", withholdNodeArg(0, undefined));
    }
    var children = [elementProto, characterDataProto, documentTypeProto];
    for (var ch = 0; ch < children.length; ch++) {
      wrapMethod(children[ch], "before", withholdNodeArgs);
      wrapMethod(children[ch], "after", withholdNodeArgs);
      wrapMethod(children[ch], "replaceWith", withholdNodeArgs);
    }
    wrapMethod(elementProto, "insertAdjacentElement", withholdNodeArg(1, null));
    wrapMethod(rangeProto, "insertNode", withholdNodeArg(0, undefined));
    wrapMethod(rangeProto, "surroundContents", withholdNodeArg(0, undefined));
    (function() {
      var existing = descriptorOf(documentProto, "body");
      if (!existing || typeof existing.set !== "function") return;
      var setter = existing.set;
      var guard = withholdNodeArg(0, undefined);
      define(documentProto, "body", {
        enumerable: !!existing.enumerable,
        get: existing.get,
        set: function(value) {
          var args = [value];
          if (guard(this, args) === "run") return apply(setter, this, args);
        }
      });
    })();
    function removeForbiddenThroughTemplates(root, query) {
      if (!removeForbidden(root, query)) return false;
      var templates;
      try { templates = apply(query, root, ["template"]); } catch (e) { return false; }
      var count = read(getListLength, templates);
      if (typeof count !== "number") return false;
      for (var i = 0; i < count; i++) {
        var content = read(getTemplateContent, invoke(listItem, templates, [i]));
        if (isObject(content) && !removeForbiddenThroughTemplates(content, fragmentQuery)) return false;
      }
      return true;
    }
    function sweepMadeDocument(target, name, check) {
      var original = methodOf(target, name);
      if (!original) return;
      define(target, name, {
        writable: false,
        enumerable: false,
        value: function() {
          if (check) check(arguments);
          var made = apply(original, this, arguments);
          if (!removeStylesheetInstructions(made, documentQuery)) refuseStylesheetInstruction();
          if (!removeForbiddenThroughTemplates(made, documentQuery)) refuse();
          return made;
        }
      });
    }
    sweepMadeDocument(proto("DOMImplementation"), "createDocument");
    sweepMadeDocument(proto("DOMParser"), "parseFromString", function(args) {
      var text = coerceStringArg(args, 0);
      if (text !== undefined && markupHoldsForbidden(text)) refuse();
    });

    function sweep(records) {
      for (var r = 0; r < records.length; r++) {
        var record = records[r];
        var target = read(getRecordTarget, record);
        if (isForbiddenElement(target)) invoke(elementRemove, target, []);
        var added = read(getRecordAdded, record);
        var count = read(getListLength, added);
        for (var a = 0; a < count; a++) {
          var node = invoke(listItem, added, [a]);
          if (isForbiddenElement(node)) {
            invoke(elementRemove, node, []);
          } else if (isElement(node)) {
            removeForbidden(node, elementQuery);
            removeStylesheetInstructions(node, elementQuery);
          } else if (read(getNodeType, node) === 7 && isStylesheetInstruction(node)) {
            invoke(characterDataRemove, node, []);
          }
        }
      }
    }
    var observe = methodOf(proto("MutationObserver"), "observe");
    var watched = create(null);
    watched.childList = true;
    watched.subtree = true;
    watched.attributes = true;
    var observer = null;
    try {
      removeForbidden(document, documentQuery);
      observer = new MutationObserver(sweep);
      apply(observe, observer, [document, watched]);
    } catch (e) {}
    (function() {
      var attach = methodOf(elementProto, "attachShadow");
      if (!attach || !observer) return;
      var notClonable = create(null);
      notClonable.value = false;
      try {
        defineProperty(elementProto, "attachShadow", {
          writable: true,
          enumerable: true,
          configurable: true,
          value: function(init) {
            if (isObject(init)) {
              arguments[0] = create(init);
              defineProperty(arguments[0], "clonable", notClonable);
            }
            var root = apply(attach, this, arguments);
            apply(observe, observer, [root, watched]);
            return root;
          }
        });
      } catch (e) {}
    })();
  })();`}function M(e){let t=e?.mediatedOpens,n=(e?.appLinks??`https-hop`)===`as-written`;return`(function() {
    ${t===void 0?`function parentOpens(url) { return false; }`:`function parentOpens(url) {
      if (window.parent === window) return false;
      var href = String(url);
      try { href = new URL(href, document.baseURI).href; } catch (e) {}
      window.parent.postMessage({
        type: ${k(a)},
        shareId: ${k(t.shareId)},
        href: href
      }, '*');
      return true;
    }`}

    function canvasLinkHref(el) {
      return el.getAttribute('href') || el.getAttribute('xlink:href') || '';
    }

    function isCanvasFragmentHref(href) {
      return String(href || '').replace(/^\\s+|\\s+$/g, '').charAt(0) === '#';
    }

    function isEmptyCanvasHref(href) {
      return String(href || '').replace(/^\\s+|\\s+$/g, '').length === 0;
    }

    var appLinkProtocols = ${k(T)};
    var appLinkHopRoutes = ${k(D)};

    function isAppLinkProtocol(protocol) {
      return appLinkProtocols.indexOf(protocol) !== -1;
    }

    function canvasHrefProtocol(href) {
      if (isEmptyCanvasHref(href) || isCanvasFragmentHref(href)) return null;
      try {
        return new URL(String(href || '').replace(/^\\s+|\\s+$/g, ''), 'https://canvas.invalid/').protocol;
      } catch (e) {
        return null;
      }
    }

    function isOpenableCanvasHref(href) {
      var protocol = canvasHrefProtocol(href);
      return protocol === 'http:' ||
        protocol === 'https:' ||
        protocol === 'mailto:' ||
        protocol === 'tel:' ||
        isAppLinkProtocol(protocol);
    }

    function appLinkHttpsHop(href) {
      var url;
      try {
        url = new URL(String(href || '').replace(/^\\s+|\\s+$/g, ''));
      } catch (e) {
        return null;
      }
      if (!isAppLinkProtocol(url.protocol) ||
        url.host !== ${k(`app`)} ||
        url.username || url.password || url.hash ||
        url.pathname.indexOf('/v1/') !== 0) {
        return null;
      }
      var route = url.pathname.slice(4).replace(/\\/+$/, '');
      if (appLinkHopRoutes.indexOf(route) === -1) return null;
      return ${k(E)} + route + url.search;
    }

    function canvasOpenTarget(url) {
      var href = String(url == null ? '' : url);
      var protocol = canvasHrefProtocol(href);
      if (!isOpenableCanvasHref(href)) return null;
      if (!isAppLinkProtocol(protocol)) return href;
      return ${n?`href`:`appLinkHttpsHop(href)`};
    }

    function canvasAnchorOpenUrl(anchor) {
      var written = canvasLinkHref(anchor).replace(/^\\s+|\\s+$/g, '');
      if (written.indexOf(${JSON.stringify(`${o}/`)}) === 0) {
        return written;
      }
      if (typeof anchor.href === 'string' && anchor.href) {
        return anchor.href;
      }
      var href = canvasLinkHref(anchor);
      try {
        return new URL(href, document.baseURI).href;
      } catch (e) {
        return href;
      }
    }

    var nativeOpen = window.open;
    function guardedOpen(url) {
      var target = canvasOpenTarget(url);
      if (target === null) {
        return null;
      }
      if (parentOpens(target)) {
        return null;
      }
      var opened = nativeOpen.call(window, target, '_blank', 'noopener,noreferrer');
      if (opened) {
        try { opened.opener = null; } catch (e) {}
      }
      return null;
    }
    window.open = guardedOpen;
    try { Window.prototype.open = guardedOpen; } catch (e) {}

    function forceCanvasAnchorBlank(anchor) {
      var href = canvasLinkHref(anchor);
      if (isEmptyCanvasHref(href) || isCanvasFragmentHref(href)) {
        if (anchor.getAttribute('target') != null) {
          anchor.removeAttribute('target');
        }
        return;
      }
      if (anchor.getAttribute('target') !== '_blank') {
        anchor.setAttribute('target', '_blank');
      }
      var rel = (anchor.getAttribute('rel') || '').split(/\\s+/).filter(Boolean);
      if (rel.indexOf('noopener') === -1) rel.push('noopener');
      if (rel.indexOf('noreferrer') === -1) rel.push('noreferrer');
      var nextRel = rel.join(' ');
      if (anchor.getAttribute('rel') !== nextRel) {
        anchor.setAttribute('rel', nextRel);
      }
    }

    function stampAnchors(root) {
      if (!root || !root.querySelectorAll) return;
      var anchors = root.querySelectorAll('a[href], area[href], a[*|href]');
      for (var i = 0; i < anchors.length; i++) {
        forceCanvasAnchorBlank(anchors[i]);
      }
    }

    function closestCanvasLink(target) {
      if (!target || !target.closest) return null;
      return target.closest('a[href], area[href], a[*|href]');
    }

    function openCanvasAnchor(anchor) {
      var href = canvasLinkHref(anchor);
      if (!isOpenableCanvasHref(href)) return false;
      forceCanvasAnchorBlank(anchor);
      window.open(canvasAnchorOpenUrl(anchor), '_blank', 'noopener,noreferrer');
      return true;
    }

    function onActivate(event) {
      if (event.defaultPrevented) return;
      if (event.type === 'click' && event.button !== 0) return;
      if (event.type === 'auxclick' && event.button !== 1) return;
      var anchor = closestCanvasLink(event.target);
      if (!anchor) return;
      var href = canvasLinkHref(anchor);
      if (isEmptyCanvasHref(href)) {
        event.preventDefault();
        return;
      }
      if (isCanvasFragmentHref(href)) {
        forceCanvasAnchorBlank(anchor);
        if (event.type === 'auxclick' || event.ctrlKey || event.metaKey || event.shiftKey) {
          event.preventDefault();
        }
        return;
      }
      if (!openCanvasAnchor(anchor)) {
        event.preventDefault();
        return;
      }
      event.preventDefault();
    }

    document.addEventListener('click', onActivate, true);
    document.addEventListener('auxclick', onActivate, true);

    function observe(root) {
      stampAnchors(root);
      if (typeof MutationObserver === 'undefined') return;
      var observer = new MutationObserver(function(records) {
        for (var i = 0; i < records.length; i++) {
          var record = records[i];
          if (record.type === 'attributes' && record.target && (record.target.tagName === 'A' || record.target.tagName === 'AREA')) {
            forceCanvasAnchorBlank(record.target);
            continue;
          }
          var nodes = record.addedNodes;
          for (var j = 0; j < nodes.length; j++) {
            var node = nodes[j];
            if (node.nodeType !== 1) continue;
            if ((node.tagName === 'A' || node.tagName === 'AREA') && (node.hasAttribute('href') || node.hasAttribute('xlink:href'))) {
              forceCanvasAnchorBlank(node);
            }
            stampAnchors(node);
          }
        }
      });
      observer.observe(root, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ['href', 'xlink:href', 'target', 'rel']
      });
    }

    if (document.body) {
      observe(document.body);
    } else {
      document.addEventListener('DOMContentLoaded', function() {
        observe(document.body);
      });
    }
  })();`}function N(){return{title:e._({id:`6WdDG7`}),loading:e._({id:`CA9WL5`}),failed:e._({id:`+UWblZ`}),unavailable:e._({id:`20xrzO`}),retry:e._({id:`KDw4GX`}),deleted:e._({id:`RiHAtO`})}}var ee=3e3,P=`data-sand-widget-target`,F=`data-sand-widget-path`,I=`data-sand-widget-pending`,L=P,R=F,z=[`html,body,#root,body>#root>#status{min-height:0!important}`,`html{scrollbar-gutter:auto!important}`,`body{padding:20px!important}`,`html[${I}] #root>:not(#status){position:absolute!important;inset-inline:0!important;visibility:hidden!important}`,`[${R}]{display:block!important;margin:0!important;padding:0!important;gap:0!important;min-height:0!important;max-width:none!important;border:0!important;border-radius:0!important;background:none!important;box-shadow:none!important}`,`[${R}]>:not([${R}]):not([${L}]){display:none!important}`].join(`
`);function B(e){return`(function () {
  const widgetId = ${C(e)};
  const root = document.getElementById("root");
  if (!root) return;
  const loading = document.getElementById("status");
  const html = document.documentElement;
  const host = window.parent;
  const sendToHost = host.postMessage.bind(host);
  const style = document.createElement("style");
  style.textContent = ${JSON.stringify(z)};
  document.head.appendChild(style);
  html.setAttribute("${I}", "");
  let mounted = false;
  let missingTimer = 0;
  let reportedMissing = false;
  const widget = () => {
    const node = document.getElementById(widgetId);
    if (!node || node === root || !root.contains(node)) return null;
    return node.parentElement === root && node.id === "status" ? null : node;
  };
  const mark = (target) => {
    const path = new Set();
    for (let node = target && target.parentElement; node && root.contains(node); node = node.parentElement) {
      path.add(node);
    }
    for (const node of Array.from(document.querySelectorAll("[${R}]"))) {
      if (!path.has(node)) node.removeAttribute("${R}");
    }
    for (const node of Array.from(document.querySelectorAll("[${L}]"))) {
      if (node !== target) node.removeAttribute("${L}");
    }
    for (const node of path) {
      if (!node.hasAttribute("${R}")) node.setAttribute("${R}", "");
    }
    if (target) {
      if (!target.hasAttribute("${L}")) target.setAttribute("${L}", "");
      html.removeAttribute("${I}");
    } else {
      html.setAttribute("${I}", "");
    }
  };
  const reportMissing = () => {
    missingTimer = 0;
    if (widget()) return;
    reportedMissing = true;
    sendToHost({ type: "${x}" }, "*");
  };
  const update = () => {
    if (!mounted && !root.contains(loading)) mounted = true;
    const target = widget();
    mark(target);
    if (target) {
      clearTimeout(missingTimer);
      missingTimer = 0;
    } else if (mounted && !missingTimer && !reportedMissing) {
      missingTimer = setTimeout(reportMissing, ${ee});
    }
  };
  new MutationObserver(update).observe(root, { childList: true, subtree: true });
  update();
})();`}var V=`(function () {
  const beforeMount = window.__sandCanvasBeforeMount;
  if (!beforeMount) return;
  const guarded = (render) => function () {
    const canvas = this.domElement;
    if (canvas && canvas.getClientRects().length === 0) return;
    return render.apply(this, arguments);
  };
  window.__sandCanvasBeforeMount = beforeMount.then(() => {
    const Renderer = window.THREE && window.THREE.WebGLRenderer;
    if (typeof Renderer !== "function") return;
    const proto = Renderer.prototype;
    const method = Object.getOwnPropertyDescriptor(proto, "render");
    if (method && typeof method.value === "function") {
      proto.render = guarded(method.value);
      return;
    }
    Object.defineProperty(proto, "render", {
      configurable: true,
      set(render) {
        Object.defineProperty(this, "render", {
          value: typeof render === "function" ? guarded(render) : render,
          writable: true,
          configurable: true,
          enumerable: true,
        });
      },
    });
  });
})();`;function H(e){return`${B(e)}\n${V}\n${p(40,I)}`}var U={"content-type":w,"content-security-policy":s(v),"permissions-policy":t,"referrer-policy":`no-referrer`,"x-content-type-options":`nosniff`,"cache-control":`no-store`},W={...U,"x-dns-prefetch-control":`off`};function G(e){let t=i(n[e]),a=e=>{let n=t[e];return r(n!==void 0,e),n};return{background:a(`--sand-bg-elevated`),foreground:a(`--sand-text-primary`),primary:a(`--sand-bg-accent-primary`),status:a(`--sand-text-secondary`),scrollbar:a(`--sand-border-primary-translucent`),hover:a(`--sand-bg-secondary`)}}var K={light:G(`light`),dark:G(`dark`)},q=`${`(function() {
    window.open = function(url) {
      try { parent.postMessage({ type: ${JSON.stringify(S)}, url: String(url) }, '*'); } catch (e) {}
      return null;
    };
  })();`}\n${`(function() {
    var at = null;
    var isQueued = false;
    var post = function(point) {
      try { parent.postMessage({ type: ${JSON.stringify(g)}, at: point }, '*'); } catch (e) {}
    };
    addEventListener('pointermove', function(event) {
      at = { x: event.clientX, y: event.clientY };
      if (isQueued) return;
      isQueued = true;
      requestAnimationFrame(function() {
        isQueued = false;
        if (at !== null) post(at);
      });
    }, { capture: true, passive: true });
    document.documentElement.addEventListener('pointerleave', function() {
      at = null;
      post(null);
    });
  })();`}\n${M({appLinks:`as-written`})}`,J=j(),Y=`(function() {
    window.sandRunRoutine = function(automationId, context, sources) {
      try { parent.postMessage({ type: ${JSON.stringify(_)}, automationId: automationId, context: context, sources: sources }, '*'); } catch (e) {}
    };
  })();`,X=`(function() {
    window.sandRunConnectorTool = function(connector, tool, args, onDone) {
      var message = { type: ${JSON.stringify(b)}, connector: connector, tool: tool, arguments: args };
      if (onDone !== null && typeof onDone === 'object') { message.result = onDone; } else { message.instruction = onDone; }
      try { parent.postMessage(message, '*'); } catch (e) {}
    };
  })();`;function Z(e){let t=c(e);return l(t)&&typeof t.userModule==`string`?t.userModule:void 0}function Q({bundleJsonText:e,isInGroupChat:t,isVisualizationsOn:n,isAutomationOn:r,isConnectorOn:i}){let a=n||r?Z(e):void 0;return{runtimes:n&&a!==void 0?h(a):[],isPageAutomationButtonsEnabled:r,isPageConnectorButtonsEnabled:i,readsLiveSources:r&&!t&&a?.includes(`
globalThis.__cursorCanvasSources = `)===!0}}function $(e,t,n){let r=[...n.readsLiveSources?[J]:[],q,...n.isPageAutomationButtonsEnabled?[Y]:[],...n.isPageConnectorButtonsEnabled?[X]:[]].join(`
`);return e.length===0?r:`${m(u[t])}\n${r}\n${y(e)}`}function te(e,t,n,r){let i=$(e,t,n);return r===void 0?i:`${i}\n${H(r)}`}function ne(e){return f({words:e.words,bundleJsonText:e.bundleJsonText,dataJsonText:e.dataJsonText,theme:e.theme,colors:K[e.theme],linkGuardScript:te(e.runtimes,e.room??`card`,{isPageAutomationButtonsEnabled:e.isPageAutomationButtonsEnabled===!0,isPageConnectorButtonsEnabled:e.isPageConnectorButtonsEnabled===!0,readsLiveSources:e.readsLiveSources===!0},e.widgetId),...e.typeface===void 0?{}:{typeface:e.typeface},...e.pendingAssets===void 0?{}:{pendingAssets:e.pendingAssets},...e.widgetId===void 0?{}:{widgetId:e.widgetId},...e.assetMetadata===void 0?{}:{assetMetadata:e.assetMetadata},...e.kitLocale===void 0?{}:{kitLocale:e.kitLocale}})}function re({content:e,frame:t,gates:n,typeface:r,kitLocale:i}){return{...e,...Q({bundleJsonText:e.bundleJsonText,isInGroupChat:t.isInGroupChat,...n}),theme:t.theme,room:t.room,...r===void 0?{}:{typeface:r},...i===void 0?{}:{kitLocale:i},words:N(),...t.widgetId===void 0?{}:{widgetId:t.widgetId}}}function ie(e,t,n=`unavailable`){return d({colors:K[e],theme:e,reason:n,words:t})}export{U as SAND_CANVAS_FRAME_RESPONSE_HEADERS,W as SAND_CANVAS_LIVE_FRAME_RESPONSE_HEADERS,ie as buildSandCanvasErrorFrameHtml,ne as buildSandCanvasFrameHtml,re as sandCanvasFrameHtmlInput};
//# debugId=8f26377d-6cae-41a0-9757-28930ffb9103
