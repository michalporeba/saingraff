(async function () {
  const response = await fetch("/assets/graph.json");
  const graph = await response.json();

  const svg = document.getElementById("graph-canvas");
  const searchBox = document.getElementById("search-box");
  const typeFilter = document.getElementById("type-filter");
  const showExternal = document.getElementById("show-external");
  const selectionContent = document.getElementById("selection-content");

  const width = 1200;
  const height = 800;
  const centerX = width / 2;
  const centerY = height / 2;

  const baseNodes = graph.nodes.map((node, index) => ({
    ...node,
    x: centerX + Math.cos(index) * 250 + (index % 7) * 12,
    y: centerY + Math.sin(index) * 250 + (index % 5) * 16,
    vx: 0,
    vy: 0,
  }));

  const nodeById = new Map(baseNodes.map((node) => [node.id, node]));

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

  function filteredGraph() {
    const nodes = baseNodes.filter(passesFilters);
    const visible = new Set(nodes.map((node) => node.id));
    const edges = graph.edges.filter((edge) => visible.has(edge.source) && visible.has(edge.target));
    return { nodes, edges };
  }

  function layout(nodes, edges) {
    const iterations = 180;
    for (let step = 0; step < iterations; step += 1) {
      for (const node of nodes) {
        node.vx *= 0.85;
        node.vy *= 0.85;
      }
      for (let i = 0; i < nodes.length; i += 1) {
        for (let j = i + 1; j < nodes.length; j += 1) {
          const a = nodes[i];
          const b = nodes[j];
          let dx = b.x - a.x;
          let dy = b.y - a.y;
          let distance = Math.sqrt(dx * dx + dy * dy) || 1;
          const force = 1800 / (distance * distance);
          dx /= distance;
          dy /= distance;
          a.vx -= dx * force;
          a.vy -= dy * force;
          b.vx += dx * force;
          b.vy += dy * force;
        }
      }
      for (const edge of edges) {
        const source = nodeById.get(edge.source);
        const target = nodeById.get(edge.target);
        if (!source || !target) {
          continue;
        }
        const dx = target.x - source.x;
        const dy = target.y - source.y;
        const distance = Math.sqrt(dx * dx + dy * dy) || 1;
        const desired = 140;
        const force = (distance - desired) * 0.004;
        source.vx += dx * force;
        source.vy += dy * force;
        target.vx -= dx * force;
        target.vy -= dy * force;
      }
      for (const node of nodes) {
        node.vx += (centerX - node.x) * 0.0009;
        node.vy += (centerY - node.y) * 0.0009;
        node.x = Math.max(40, Math.min(width - 40, node.x + node.vx));
        node.y = Math.max(40, Math.min(height - 40, node.y + node.vy));
      }
    }
  }

  function details(node) {
    const typeText = node.types.join(", ") || "Unclassified";
    if (node.page_url) {
      selectionContent.innerHTML = `<p><strong>${node.label}</strong></p><p>${typeText}</p><p><a href="${node.page_url}">Open entity page</a></p>`;
    } else {
      selectionContent.innerHTML = `<p><strong>${node.label}</strong></p><p>${typeText}</p><p class="meta">${node.id}</p>`;
    }
  }

  function render() {
    const { nodes, edges } = filteredGraph();
    layout(nodes, edges);
    svg.innerHTML = "";

    for (const edge of edges) {
      const source = nodeById.get(edge.source);
      const target = nodeById.get(edge.target);
      if (!source || !target) {
        continue;
      }
      const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      line.setAttribute("class", "edge-line");
      line.setAttribute("x1", source.x);
      line.setAttribute("y1", source.y);
      line.setAttribute("x2", target.x);
      line.setAttribute("y2", target.y);
      svg.appendChild(line);
    }

    for (const node of nodes) {
      const group = document.createElementNS("http://www.w3.org/2000/svg", "g");
      const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("class", "node-circle");
      circle.setAttribute("cx", node.x);
      circle.setAttribute("cy", node.y);
      circle.setAttribute("r", node.external ? 10 : 14);
      circle.setAttribute("fill", node.external ? "#d7dce7" : "#0d5c63");
      circle.addEventListener("click", () => {
        details(node);
        if (node.page_url) {
          window.location.href = node.page_url;
        }
      });
      group.appendChild(circle);

      const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
      text.setAttribute("class", "node-text");
      text.setAttribute("x", node.x + 18);
      text.setAttribute("y", node.y + 4);
      text.textContent = node.label;
      group.appendChild(text);
      svg.appendChild(group);
    }

    selectionContent.textContent = `${nodes.length} visible nodes, ${edges.length} edges`;
  }

  searchBox.addEventListener("input", render);
  typeFilter.addEventListener("change", render);
  showExternal.addEventListener("change", render);
  render();
})();
