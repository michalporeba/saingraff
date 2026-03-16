(async function () {
  const response = await fetch("/assets/graph.json");
  const graph = await response.json();

  const svg = document.getElementById("graph-canvas");
  const searchBox = document.getElementById("search-box");
  const typeFilter = document.getElementById("type-filter");
  const showExternal = document.getElementById("show-external");
  const selectionContent = document.getElementById("selection-content");
  const resetButton = document.getElementById("reset-view");
  const refreshButton = document.getElementById("refresh-layout");

  const width = 1600;
  const height = 1000;
  const centerX = width / 2;
  const centerY = height / 2;
  const baseRadius = 14;

  const baseNodes = graph.nodes.map((node, index) => ({
    ...node,
    x: centerX + Math.cos(index * 0.8) * (220 + (index % 5) * 45),
    y: centerY + Math.sin(index * 0.8) * (220 + (index % 7) * 32),
    vx: 0,
    vy: 0,
  }));
  const nodeById = new Map(baseNodes.map((node) => [node.id, node]));

  let visibleNodes = [];
  let visibleEdges = [];
  let selectedId = null;
  let viewport = { scale: 1, tx: 0, ty: 0 };
  let dragNode = null;
  let pointerMoved = false;
  let panState = null;

  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  const viewportGroup = document.createElementNS("http://www.w3.org/2000/svg", "g");
  const edgeGroup = document.createElementNS("http://www.w3.org/2000/svg", "g");
  const nodeGroup = document.createElementNS("http://www.w3.org/2000/svg", "g");
  viewportGroup.append(edgeGroup, nodeGroup);
  svg.appendChild(viewportGroup);

  function visibleNodeSet() {
    return new Set(visibleNodes.map((node) => node.id));
  }

  function passesFilters(node) {
    const searchValue = searchBox.value.trim().toLowerCase();
    const selectedType = typeFilter.value;
    if (!showExternal.checked && node.external) {
      return false;
    }
    if (searchValue && !node.label.toLowerCase().includes(searchValue)) {
      return false;
    }
    if (selectedType && !node.types.includes(selectedType)) {
      return false;
    }
    return true;
  }

  function recomputeVisible() {
    visibleNodes = baseNodes.filter(passesFilters);
    const visible = visibleNodeSet();
    visibleEdges = graph.edges.filter((edge) => visible.has(edge.source) && visible.has(edge.target));
    if (selectedId && !visible.has(selectedId)) {
      selectedId = null;
    }
  }

  function runLayout() {
    const nodes = visibleNodes;
    const iterations = 220;
    for (let step = 0; step < iterations; step += 1) {
      for (const node of nodes) {
        node.vx *= 0.82;
        node.vy *= 0.82;
      }
      for (let i = 0; i < nodes.length; i += 1) {
        for (let j = i + 1; j < nodes.length; j += 1) {
          const a = nodes[i];
          const b = nodes[j];
          let dx = b.x - a.x;
          let dy = b.y - a.y;
          const distance = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
          const repulsion = 2800 / (distance * distance);
          dx /= distance;
          dy /= distance;
          a.vx -= dx * repulsion;
          a.vy -= dy * repulsion;
          b.vx += dx * repulsion;
          b.vy += dy * repulsion;
        }
      }
      for (const edge of visibleEdges) {
        const source = nodeById.get(edge.source);
        const target = nodeById.get(edge.target);
        if (!source || !target) {
          continue;
        }
        const dx = target.x - source.x;
        const dy = target.y - source.y;
        const distance = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
        const desired = edge.target.includes("/resource/") ? 170 : 150;
        const attraction = (distance - desired) * 0.004;
        source.vx += dx * attraction;
        source.vy += dy * attraction;
        target.vx -= dx * attraction;
        target.vy -= dy * attraction;
      }
      for (const node of nodes) {
        node.vx += (centerX - node.x) * 0.0008;
        node.vy += (centerY - node.y) * 0.0008;
        node.x = Math.max(50, Math.min(width - 50, node.x + node.vx));
        node.y = Math.max(50, Math.min(height - 50, node.y + node.vy));
      }
    }
  }

  function applyViewport() {
    viewportGroup.setAttribute("transform", `translate(${viewport.tx} ${viewport.ty}) scale(${viewport.scale})`);
  }

  function fitView() {
    if (visibleNodes.length === 0) {
      viewport = { scale: 1, tx: 0, ty: 0 };
      applyViewport();
      return;
    }
    const minX = Math.min(...visibleNodes.map((node) => node.x));
    const maxX = Math.max(...visibleNodes.map((node) => node.x));
    const minY = Math.min(...visibleNodes.map((node) => node.y));
    const maxY = Math.max(...visibleNodes.map((node) => node.y));
    const contentWidth = Math.max(maxX - minX, 200);
    const contentHeight = Math.max(maxY - minY, 200);
    const scale = Math.min(width / (contentWidth + 180), height / (contentHeight + 180), 1.65);
    viewport.scale = Math.max(0.25, scale);
    viewport.tx = width / 2 - ((minX + maxX) / 2) * viewport.scale;
    viewport.ty = height / 2 - ((minY + maxY) / 2) * viewport.scale;
    applyViewport();
  }

  function graphPointFromEvent(event) {
    const rect = svg.getBoundingClientRect();
    const svgX = ((event.clientX - rect.left) / rect.width) * width;
    const svgY = ((event.clientY - rect.top) / rect.height) * height;
    return {
      x: (svgX - viewport.tx) / viewport.scale,
      y: (svgY - viewport.ty) / viewport.scale,
    };
  }

  function highlightedSet() {
    if (!selectedId) {
      return { nodes: new Set(), edges: new Set() };
    }
    const nodes = new Set([selectedId]);
    const edges = new Set();
    for (const edge of visibleEdges) {
      if (edge.source === selectedId || edge.target === selectedId) {
        edges.add(`${edge.source}|${edge.target}|${edge.label}`);
        nodes.add(edge.source);
        nodes.add(edge.target);
      }
    }
    return { nodes, edges };
  }

  function renderSelection() {
    if (!selectedId) {
      selectionContent.innerHTML = `<p class="meta">${visibleNodes.length} visible nodes, ${visibleEdges.length} edges.</p>`;
      return;
    }
    const node = nodeById.get(selectedId);
    if (!node) {
      selectionContent.textContent = "Choose a node.";
      return;
    }
    const neighbours = visibleEdges.filter((edge) => edge.source === selectedId || edge.target === selectedId).map((edge) => {
      const otherId = edge.source === selectedId ? edge.target : edge.source;
      return nodeById.get(otherId);
    }).filter(Boolean);
    const items = neighbours.map((neighbour) => {
      if (neighbour.page_url) {
        return `<li><a href="${neighbour.page_url}">${neighbour.label}</a></li>`;
      }
      return `<li>${neighbour.label}</li>`;
    }).join("");
    selectionContent.innerHTML = `
      <p><strong>${node.label}</strong></p>
      <p class="meta">${node.types.join(", ") || "Unclassified"}</p>
      ${node.page_url ? `<div class="selection-actions"><a class="button" href="${node.page_url}">Open entity page</a></div>` : ""}
      <p class="meta">${neighbours.length} connected nodes</p>
      ${items ? `<ul class="entity-list">${items}</ul>` : `<p class="meta">No visible neighbours.</p>`}
    `;
  }

  function render() {
    edgeGroup.innerHTML = "";
    nodeGroup.innerHTML = "";
    const highlights = highlightedSet();

    for (const edge of visibleEdges) {
      const source = nodeById.get(edge.source);
      const target = nodeById.get(edge.target);
      if (!source || !target) {
        continue;
      }
      const edgeKey = `${edge.source}|${edge.target}|${edge.label}`;
      const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      line.setAttribute("class", `edge-line${highlights.edges.has(edgeKey) ? " is-highlighted" : ""}`);
      line.setAttribute("x1", source.x);
      line.setAttribute("y1", source.y);
      line.setAttribute("x2", target.x);
      line.setAttribute("y2", target.y);
      edgeGroup.appendChild(line);
    }

    for (const node of visibleNodes) {
      const group = document.createElementNS("http://www.w3.org/2000/svg", "g");
      group.dataset.nodeId = node.id;

      const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("class", `node-circle${highlights.nodes.has(node.id) ? " is-selected" : ""}`);
      circle.setAttribute("cx", node.x);
      circle.setAttribute("cy", node.y);
      circle.setAttribute("r", node.external ? 10 : baseRadius);
      circle.setAttribute("fill", node.external ? "#d7dce7" : "#0d5c63");
      group.appendChild(circle);

      const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
      text.setAttribute("class", "node-text");
      text.setAttribute("x", node.x + 18);
      text.setAttribute("y", node.y + 4);
      text.textContent = node.label;
      group.appendChild(text);

      group.addEventListener("pointerdown", (event) => {
        dragNode = node;
        pointerMoved = false;
        svg.classList.add("is-dragging");
        group.setPointerCapture(event.pointerId);
        event.stopPropagation();
      });

      group.addEventListener("pointermove", (event) => {
        if (!dragNode || dragNode.id !== node.id) {
          return;
        }
        pointerMoved = true;
        const point = graphPointFromEvent(event);
        node.x = point.x;
        node.y = point.y;
        render();
      });

      group.addEventListener("pointerup", (event) => {
        if (!dragNode || dragNode.id !== node.id) {
          return;
        }
        if (!pointerMoved) {
          selectedId = node.id;
          renderSelection();
        }
        dragNode = null;
        svg.classList.remove("is-dragging");
        group.releasePointerCapture(event.pointerId);
        render();
      });

      nodeGroup.appendChild(group);
    }

    renderSelection();
  }

  svg.addEventListener("pointerdown", (event) => {
    if (event.target !== svg) {
      return;
    }
    panState = {
      x: event.clientX,
      y: event.clientY,
      tx: viewport.tx,
      ty: viewport.ty,
    };
    svg.classList.add("is-panning");
  });

  svg.addEventListener("pointermove", (event) => {
    if (!panState || dragNode) {
      return;
    }
    viewport.tx = panState.tx + (event.clientX - panState.x);
    viewport.ty = panState.ty + (event.clientY - panState.y);
    applyViewport();
  });

  svg.addEventListener("pointerup", () => {
    panState = null;
    svg.classList.remove("is-panning");
  });

  svg.addEventListener("pointerleave", () => {
    panState = null;
    if (!dragNode) {
      svg.classList.remove("is-panning");
    }
  });

  svg.addEventListener("wheel", (event) => {
    event.preventDefault();
    const delta = event.deltaY < 0 ? 1.12 : 0.89;
    const point = graphPointFromEvent(event);
    const nextScale = Math.min(4, Math.max(0.18, viewport.scale * delta));
    viewport.tx = event.offsetX / svg.clientWidth * width - point.x * nextScale;
    viewport.ty = event.offsetY / svg.clientHeight * height - point.y * nextScale;
    viewport.scale = nextScale;
    applyViewport();
  }, { passive: false });

  function applyFiltersAndRender(runFreshLayout) {
    recomputeVisible();
    if (runFreshLayout) {
      runLayout();
      fitView();
    }
    render();
  }

  searchBox.addEventListener("input", () => applyFiltersAndRender(false));
  typeFilter.addEventListener("change", () => applyFiltersAndRender(true));
  showExternal.addEventListener("change", () => applyFiltersAndRender(true));
  resetButton.addEventListener("click", () => {
    fitView();
    render();
  });
  refreshButton.addEventListener("click", () => {
    runLayout();
    fitView();
    render();
  });

  recomputeVisible();
  runLayout();
  fitView();
  render();
})();
