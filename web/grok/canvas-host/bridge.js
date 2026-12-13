(function() {
    window.open = function(url) {
      try { parent.postMessage({ type: "sand-canvas-frame-open-link", url: String(url) }, '*'); } catch (e) {}
      return null;
    };
  })();
(function() {
    var at = null;
    var isQueued = false;
    var post = function(point) {
      try { parent.postMessage({ type: "sand-canvas-frame-pointer", at: point }, '*'); } catch (e) {}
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
  })();
(function() {
    function parentOpens(url) { return false; }

    function canvasLinkHref(el) {
      return el.getAttribute('href') || el.getAttribute('xlink:href') || '';
    }

    function isCanvasFragmentHref(href) {
      return String(href || '').replace(/^\s+|\s+$/g, '').charAt(0) === '#';
    }

    function isEmptyCanvasHref(href) {
      return String(href || '').replace(/^\s+|\s+$/g, '').length === 0;
    }

    var appLinkProtocols = ["grokbot:","sand:"];
    var appLinkHopRoutes = ["agent","bot-template","marketplace","plugin/add","plugin/native","referral","settings"];

    function isAppLinkProtocol(protocol) {
      return appLinkProtocols.indexOf(protocol) !== -1;
    }

    function canvasHrefProtocol(href) {
      if (isEmptyCanvasHref(href) || isCanvasFragmentHref(href)) return null;
      try {
        return new URL(String(href || '').replace(/^\s+|\s+$/g, ''), 'https://canvas.invalid/').protocol;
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
        url = new URL(String(href || '').replace(/^\s+|\s+$/g, ''));
      } catch (e) {
        return null;
      }
      if (!isAppLinkProtocol(url.protocol) ||
        url.host !== "app" ||
        url.username || url.password || url.hash ||
        url.pathname.indexOf('/v1/') !== 0) {
        return null;
      }
      var route = url.pathname.slice(4).replace(/\/+$/, '');
      if (appLinkHopRoutes.indexOf(route) === -1) return null;
      return "https://cursor.com/grok-bot/link/v1/" + route + url.search;
    }

    function canvasOpenTarget(url) {
      var href = String(url == null ? '' : url);
      var protocol = canvasHrefProtocol(href);
      if (!isOpenableCanvasHref(href)) return null;
      if (!isAppLinkProtocol(protocol)) return href;
      return href;
    }

    function canvasAnchorOpenUrl(anchor) {
      var written = canvasLinkHref(anchor).replace(/^\s+|\s+$/g, '');
      if (written.indexOf("/cursor/stores/user/canvases/") === 0) {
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
      var rel = (anchor.getAttribute('rel') || '').split(/\s+/).filter(Boolean);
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
  })();
(function() {
    window.sandRunRoutine = function(automationId, context, sources) {
      try { parent.postMessage({ type: "sand-canvas-frame-run-routine", automationId: automationId, context: context, sources: sources }, '*'); } catch (e) {}
    };
  })();
(function() {
    window.sandRunConnectorTool = function(connector, tool, args, onDone) {
      var message = { type: "sand-canvas-frame-run-connector-tool", connector: connector, tool: tool, arguments: args };
      if (onDone !== null && typeof onDone === 'object') { message.result = onDone; } else { message.instruction = onDone; }
      try { parent.postMessage(message, '*'); } catch (e) {}
    };
  })();