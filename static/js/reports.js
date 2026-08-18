(function (window, document) {
  'use strict';

  var tabRequestController = null;

  function cssVar(name, fallback) {
    /* Read Reports-scoped theme tokens first so chart colours match the white
       report surfaces without changing the application's page-level theme. */
    var reportTheme = document.querySelector('.reports-shell.reports-details-page');
    var value = reportTheme
      ? getComputedStyle(reportTheme).getPropertyValue(name).trim()
      : '';

    if (!value) {
      value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    }

    return value || fallback;
  }

  function rgba(hex, alpha) {
    var clean = String(hex || '').replace('#', '').trim();
    if (clean.length === 3) {
      clean = clean.split('').map(function (character) { return character + character; }).join('');
    }
    if (!/^[0-9a-fA-F]{6}$/.test(clean)) return 'rgba(79, 142, 247, ' + alpha + ')';
    var value = parseInt(clean, 16);
    return 'rgba(' + ((value >> 16) & 255) + ', ' + ((value >> 8) & 255) + ', ' + (value & 255) + ', ' + alpha + ')';
  }

  function readJSON(id, fallback, root) {
    var node = null;
    if (root && root.querySelector) node = root.querySelector('#' + id);
    if (!node) node = document.getElementById(id);
    if (!node) return fallback || [];

    try {
      return JSON.parse(node.textContent);
    } catch (error) {
      console.error('ReportsUI: unable to parse data from #' + id, error);
      return fallback || [];
    }
  }

  function number(value) {
    var parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }

  function titleCase(value) {
    return String(value || 'Unspecified')
      .replace(/_/g, ' ')
      .replace(/\b\w/g, function (letter) { return letter.toUpperCase(); });
  }

  function formatDate(value, includeYear) {
    if (!value) return '—';
    var date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: includeYear ? 'numeric' : undefined
    });
  }

  var compactNumber = new Intl.NumberFormat('en-US', {
    notation: 'compact',
    maximumFractionDigits: 1
  });
  var standardNumber = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
  var lkrNumber = new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'LKR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });

  function formatNumber(value, compact) {
    return (compact ? compactNumber : standardNumber).format(number(value));
  }

  function formatMoney(value) {
    return lkrNumber.format(number(value));
  }

  function palette() {
    return {
      accent: cssVar('--accent', '#4f8ef7'),
      accentHover: cssVar('--accent-h', '#6ba3ff'),
      success: cssVar('--success', '#34d399'),
      warning: cssVar('--warning', '#fbbf24'),
      danger: cssVar('--danger', '#f87171'),
      purple: cssVar('--purple', '#a78bfa'),
      text: cssVar('--text', '#e2e8f8'),
      muted: cssVar('--text-muted', '#7a8aad'),
      dim: cssVar('--text-dim', '#4a5a7a'),
      border: cssVar('--border', '#2e3650'),
      surface: cssVar('--surface', '#242a3a'),
      background: cssVar('--bg2', '#161b27')
    };
  }

  function applyChartDefaults() {
    if (typeof window.Chart === 'undefined') return false;
    var colors = palette();
    Chart.defaults.color = colors.muted;
    Chart.defaults.borderColor = rgba(colors.border, 0.75);
    Chart.defaults.font.family = "'IBM Plex Sans', system-ui, sans-serif";
    Chart.defaults.font.size = 11;
    Chart.defaults.plugins.tooltip.backgroundColor = colors.background;
    Chart.defaults.plugins.tooltip.titleColor = colors.text;
    Chart.defaults.plugins.tooltip.bodyColor = colors.muted;
    Chart.defaults.plugins.tooltip.borderColor = colors.border;
    Chart.defaults.plugins.tooltip.borderWidth = 1;
    Chart.defaults.plugins.tooltip.padding = 10;
    Chart.defaults.plugins.tooltip.cornerRadius = 7;
    return true;
  }

  function destroyCanvasChart(canvas) {
    if (!canvas || typeof window.Chart === 'undefined' || typeof Chart.getChart !== 'function') return;
    var chart = Chart.getChart(canvas);
    if (chart) chart.destroy();
  }

  function destroyChartsWithin(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('canvas').forEach(destroyCanvasChart);
  }

  function resizeChartsWithin(root) {
    if (!root || !root.querySelectorAll || typeof window.Chart === 'undefined' || typeof Chart.getChart !== 'function') return;
    root.querySelectorAll('canvas').forEach(function (canvas) {
      var chart = Chart.getChart(canvas);
      if (chart) chart.resize();
    });
  }

  function commonScales(options) {
    var colors = palette();
    var currency = Boolean(options && options.currency);
    var integer = Boolean(options && options.integer);
    return {
      x: {
        grid: { display: false },
        border: { color: colors.border },
        ticks: { color: colors.muted, maxRotation: 0, autoSkip: true, maxTicksLimit: 8 }
      },
      y: {
        beginAtZero: true,
        grid: { color: rgba(colors.border, 0.55) },
        border: { display: false },
        ticks: {
          color: colors.muted,
          precision: integer ? 0 : undefined,
          callback: function (value) {
            if (currency) return formatMoney(value);
            return formatNumber(value, Math.abs(number(value)) >= 1000);
          }
        }
      }
    };
  }

  function lineChart(id, labels, datasets, options) {
    if (!applyChartDefaults()) return null;
    var canvas = document.getElementById(id);
    if (!canvas) return null;
    destroyCanvasChart(canvas);

    var colors = palette();
    var settings = options || {};
    var normalized = datasets.map(function (dataset, index) {
      var color = dataset.color || [colors.accent, colors.success, colors.warning, colors.purple][index % 4];
      return Object.assign({
        borderColor: color,
        backgroundColor: rgba(color, 0.12),
        borderWidth: 2,
        pointRadius: 2,
        pointHoverRadius: 5,
        pointBackgroundColor: color,
        tension: 0.32,
        fill: dataset.fill !== false
      }, dataset, { color: undefined });
    });

    return new Chart(canvas, {
      type: 'line',
      data: { labels: labels, datasets: normalized },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            display: normalized.length > 1,
            position: 'bottom',
            labels: { usePointStyle: true, boxWidth: 7, padding: 16 }
          },
          tooltip: {
            callbacks: settings.currency ? {
              label: function (context) {
                return context.dataset.label + ': ' + formatMoney(context.parsed.y);
              }
            } : undefined
          }
        },
        scales: commonScales(settings)
      }
    });
  }

  function barChart(id, labels, datasets, options) {
    if (!applyChartDefaults()) return null;
    var canvas = document.getElementById(id);
    if (!canvas) return null;
    destroyCanvasChart(canvas);

    var colors = palette();
    var settings = options || {};
    var normalized = datasets.map(function (dataset, index) {
      var color = dataset.color || [colors.accent, colors.success, colors.warning, colors.purple][index % 4];
      return Object.assign({
        backgroundColor: rgba(color, 0.75),
        borderColor: color,
        borderWidth: 1,
        borderRadius: 5,
        borderSkipped: false,
        maxBarThickness: 42
      }, dataset, { color: undefined });
    });

    var scales = commonScales(settings);
    if (settings.horizontal) {
      scales = {
        x: scales.y,
        y: {
          grid: { display: false },
          border: { color: colors.border },
          ticks: { color: colors.muted }
        }
      };
    }

    return new Chart(canvas, {
      type: 'bar',
      data: { labels: labels, datasets: normalized },
      options: {
        indexAxis: settings.horizontal ? 'y' : 'x',
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            display: normalized.length > 1,
            position: 'bottom',
            labels: { usePointStyle: true, boxWidth: 7, padding: 16 }
          },
          tooltip: {
            callbacks: settings.currency ? {
              label: function (context) {
                var value = settings.horizontal ? context.parsed.x : context.parsed.y;
                return context.dataset.label + ': ' + formatMoney(value);
              }
            } : undefined
          }
        },
        scales: scales
      }
    });
  }

  function doughnutChart(id, labels, values, options) {
    if (!applyChartDefaults()) return null;
    var canvas = document.getElementById(id);
    if (!canvas) return null;
    destroyCanvasChart(canvas);

    var colors = palette();
    var settings = options || {};
    var chartColors = settings.colors || [
      colors.accent,
      colors.success,
      colors.warning,
      colors.purple,
      colors.danger,
      colors.accentHover,
      colors.dim
    ];

    return new Chart(canvas, {
      type: settings.pie ? 'pie' : 'doughnut',
      data: {
        labels: labels,
        datasets: [{
          data: values.map(number),
          backgroundColor: chartColors.map(function (color) { return rgba(color, 0.82); }),
          borderColor: colors.background,
          borderWidth: 3,
          hoverOffset: 5
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: settings.pie ? undefined : '62%',
        plugins: {
          legend: {
            position: 'bottom',
            labels: { usePointStyle: true, pointStyle: 'circle', boxWidth: 7, padding: 14 }
          }
        }
      }
    });
  }

  function initializeDashboardCharts(root) {
    var sales = readJSON('sales-trend-data', [], root);
    if (sales.length) {
      lineChart('salesTrendChart', sales.map(function (item) { return formatDate(item.period); }), [{
        label: 'Revenue',
        data: sales.map(function (item) { return number(item.total_revenue); })
      }], { currency: true });
    }

    var production = readJSON('production-trend-data', [], root);
    if (production.length) {
      barChart('productionTrendChart', production.map(function (item) { return formatDate(item.period); }), [{
        label: 'Orders',
        data: production.map(function (item) { return number(item.count); })
      }], { integer: true });
    }

    var productionStatus = readJSON('production-status-data', [], root);
    if (productionStatus.length) {
      doughnutChart(
        'productionStatusChart',
        productionStatus.map(function (item) { return item.status__name || 'No status'; }),
        productionStatus.map(function (item) { return item.count; })
      );
    }

    var leads = readJSON('leads-trend-data', [], root);
    if (leads.length) {
      lineChart('leadsTrendChart', leads.map(function (item) { return formatDate(item.period); }), [{
        label: 'New leads',
        data: leads.map(function (item) { return number(item.count); }),
        color: palette().success
      }], { integer: true });
    }

    var leadSources = readJSON('lead-source-data', [], root);
    if (leadSources.length) {
      doughnutChart(
        'leadSourceChart',
        leadSources.map(function (item) { return titleCase(item.source); }),
        leadSources.map(function (item) { return item.count; })
      );
    }

    var inventoryTypes = readJSON('inventory-type-data', [], root);
    if (inventoryTypes.length) {
      doughnutChart(
        'inventoryTypeChart',
        inventoryTypes.map(function (item) { return titleCase(item.item_type); }),
        inventoryTypes.map(function (item) { return item.count; })
      );
    }
  }

  function initializeSalesCharts(root) {
    var sales = readJSON('sales-over-time-data', [], root);
    if (sales.length) {
      lineChart('salesOverTimeChart', sales.map(function (item) { return formatDate(item.period); }), [{
        label: 'Revenue',
        data: sales.map(function (item) { return number(item.total_revenue); })
      }], { currency: true });
    }

    var payments = readJSON('payments-over-time-data', [], root);
    if (payments.length) {
      barChart('paymentsOverTimeChart', payments.map(function (item) { return formatDate(item.period); }), [{
        label: 'Collected',
        data: payments.map(function (item) { return number(item.total_amount); }),
        color: palette().success
      }], { currency: true });
    }

    var statuses = readJSON('sales-status-data', [], root);
    if (statuses.length) {
      doughnutChart(
        'salesStatusChart',
        statuses.map(function (item) { return item.status__name || 'No status'; }),
        statuses.map(function (item) { return item.count; })
      );
    }

    var methods = readJSON('payment-method-data', [], root);
    if (methods.length) {
      barChart('paymentMethodChart', methods.map(function (item) { return titleCase(item.payment_method); }), [{
        label: 'Collected',
        data: methods.map(function (item) { return number(item.total_amount); }),
        color: palette().purple
      }], { currency: true, horizontal: true });
    }
  }

  function updateProductionSummary(root, statuses) {
    var scope = root || document;
    var totalNode = scope.querySelector('[data-production-total-count]');
    var completedNode = scope.querySelector('[data-production-completed-count]');
    if (!totalNode && !completedNode) return;

    var total = 0;
    var completed = 0;
    (statuses || []).forEach(function (item) {
      var count = number(item.count);
      total += count;
      if (String(item.status__name || '').trim().toLowerCase() === 'completed') {
        completed += count;
      }
    });

    if (totalNode) totalNode.textContent = String(total);
    if (completedNode) completedNode.textContent = String(completed);
  }

  function initializeProductionCharts(root) {
    var statuses = readJSON('production-status-data', [], root);
    updateProductionSummary(root, statuses);

    var production = readJSON('production-over-time-data', [], root);
    if (production.length) {
      lineChart('productionOverTimeChart', production.map(function (item) { return formatDate(item.period); }), [{
        label: 'Orders',
        data: production.map(function (item) { return number(item.count); })
      }], { integer: true });
    }

    if (statuses.length) {
      doughnutChart(
        'productionStatusChart',
        statuses.map(function (item) { return item.status__name || 'No status'; }),
        statuses.map(function (item) { return item.count; })
      );
    }

    var activity = readJSON('timeline-activity-data', [], root);
    if (activity.length) {
      barChart('timelineActivityChart', activity.map(function (item) { return item.status__name || 'No status'; }), [{
        label: 'Updates',
        data: activity.map(function (item) { return number(item.count); }),
        color: palette().purple
      }], { integer: true, horizontal: true });
    }
  }

  function socialUserPerformanceData(card) {
    var queryInput = card.querySelector('[data-social-user-search]');
    var query = queryInput ? queryInput.value.trim().toLowerCase() : '';
    var labels = [];
    var totals = [];
    var converted = [];
    var rates = [];

    card.querySelectorAll('#leadUsersTable tbody tr').forEach(function (row) {
      var username = row.getAttribute('data-user-name') || '';
      if (query && username.toLowerCase().indexOf(query) === -1) return;
      labels.push(username || 'Unassigned');
      totals.push(number(row.getAttribute('data-user-total')));
      converted.push(number(row.getAttribute('data-user-converted')));
      rates.push(number(row.getAttribute('data-user-rate')));
    });

    return { labels: labels, totals: totals, converted: converted, rates: rates };
  }

  function renderSocialUserPerformanceChart(card) {
    if (!card || !applyChartDefaults()) return null;
    var canvas = card.querySelector('#leadUserPerformanceChart');
    var holder = card.querySelector('[data-social-user-chart-holder]');
    if (!canvas || !holder) return null;

    var data = socialUserPerformanceData(card);
    var colors = palette();
    holder.style.height = Math.max(230, data.labels.length * 46 + 72) + 'px';
    destroyCanvasChart(canvas);

    return new Chart(canvas, {
      type: 'bar',
      data: {
        labels: data.labels,
        datasets: [
          {
            label: 'Total Leads',
            data: data.totals,
            xAxisID: 'x',
            backgroundColor: rgba(colors.accent, 0.82),
            borderColor: colors.accent,
            borderWidth: 1,
            borderRadius: 5,
            borderSkipped: false,
            maxBarThickness: 24
          },
          {
            label: 'Converted',
            data: data.converted,
            xAxisID: 'x',
            backgroundColor: rgba(colors.success, 0.82),
            borderColor: colors.success,
            borderWidth: 1,
            borderRadius: 5,
            borderSkipped: false,
            maxBarThickness: 24
          },
          {
            label: 'Conversion Rate',
            data: data.rates,
            xAxisID: 'xPercent',
            backgroundColor: rgba(colors.purple, 0.74),
            borderColor: colors.purple,
            borderWidth: 1,
            borderRadius: 5,
            borderSkipped: false,
            maxBarThickness: 24
          }
        ]
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        animation: { duration: 180 },
        plugins: {
          legend: {
            display: true,
            position: 'bottom',
            labels: { usePointStyle: true, boxWidth: 7, padding: 14 }
          },
          tooltip: {
            callbacks: {
              label: function (context) {
                var value = number(context.parsed.x);
                return context.dataset.label + ': ' +
                  (context.dataset.xAxisID === 'xPercent' ? formatNumber(value, false) + '%' : formatNumber(value, false));
              }
            }
          }
        },
        scales: {
          x: {
            beginAtZero: true,
            position: 'bottom',
            grid: { color: rgba(colors.border, 0.50) },
            border: { display: false },
            ticks: { color: colors.muted, precision: 0 }
          },
          xPercent: {
            beginAtZero: true,
            max: 100,
            position: 'top',
            grid: { drawOnChartArea: false },
            border: { color: colors.border },
            ticks: {
              color: colors.muted,
              callback: function (value) { return value + '%'; }
            }
          },
          y: {
            grid: { display: false },
            border: { color: colors.border },
            ticks: { color: colors.text, autoSkip: false }
          }
        }
      }
    });
  }

  function bindSocialUserPerformance(root) {
    var scope = root || document;
    scope.querySelectorAll('[data-lead-user-performance-card]').forEach(function (card) {
      if (card.getAttribute('data-social-performance-bound') === 'true') return;
      card.setAttribute('data-social-performance-bound', 'true');

      var tableRadio = card.querySelector('#slPerfTable');
      var chartRadio = card.querySelector('#slPerfChart');
      var search = card.querySelector('[data-social-user-search]');
      if (!tableRadio || !chartRadio) return;

      chartRadio.addEventListener('change', function () {
        if (!chartRadio.checked) return;
        window.requestAnimationFrame(function () {
          renderSocialUserPerformanceChart(card);
        });
      });

      tableRadio.addEventListener('change', function () {
        if (!tableRadio.checked) return;
        var canvas = card.querySelector('#leadUserPerformanceChart');
        if (canvas && typeof window.Chart !== 'undefined' && typeof Chart.getChart === 'function') {
          var chart = Chart.getChart(canvas);
          if (chart) chart.resize();
        }
      });

      if (search) {
        search.addEventListener('input', function () {
          if (!chartRadio.checked) return;
          window.requestAnimationFrame(function () {
            renderSocialUserPerformanceChart(card);
          });
        });
      }

      /* Chart View can be the initial checked state. A checked radio does not
         emit a change event during page load, so explicitly render the chart
         once the visible chart panel has completed layout. Two animation
         frames avoid Chart.js reading a zero-sized canvas after the Reports
         card-height synchronization or AJAX panel replacement. */
      if (chartRadio.checked) {
        window.requestAnimationFrame(function () {
          window.requestAnimationFrame(function () {
            if (chartRadio.checked && document.documentElement.contains(card)) {
              renderSocialUserPerformanceChart(card);
            }
          });
        });
      }
    });
  }

  function initializeSocialLeadCharts(root) {
    var leads = readJSON('leads-over-time-data', [], root);
    if (leads.length) {
      lineChart('leadsOverTimeChart', leads.map(function (item) { return formatDate(item.period); }), [{
        label: 'New leads',
        data: leads.map(function (item) { return number(item.count); }),
        color: palette().success
      }], { integer: true });
    }

    var sources = readJSON('leads-source-data', [], root);
    if (sources.length) {
      doughnutChart(
        'leadsSourceChart',
        sources.map(function (item) { return titleCase(item.source); }),
        sources.map(function (item) { return item.count; })
      );
    }

    var statuses = readJSON('leads-status-data', [], root);
    if (statuses.length) {
      doughnutChart(
        'leadsStatusChart',
        statuses.map(function (item) { return titleCase(item.status); }),
        statuses.map(function (item) { return item.count; }),
        { pie: true }
      );
    }

    bindSocialUserPerformance(root);
  }

  function initializeInventoryCharts(root) {
    var transactions = readJSON('transactions-over-time-data', [], root);
    if (transactions.length) {
      lineChart('transactionsOverTimeChart', transactions.map(function (item) { return formatDate(item.period); }), [{
        label: 'Transactions',
        data: transactions.map(function (item) { return number(item.count); })
      }], { integer: true });
    }

    var valueByCategory = readJSON('inventory-value-data', [], root);
    if (valueByCategory.length) {
      barChart('inventoryValueChart', valueByCategory.map(function (item) {
        return item.category__name || 'Uncategorised';
      }), [{
        label: 'Inventory value',
        data: valueByCategory.map(function (item) { return number(item.total_value); }),
        color: palette().success
      }], { currency: true, horizontal: true });
    }

    var types = readJSON('items-type-data', [], root);
    if (types.length) {
      doughnutChart(
        'itemsTypeChart',
        types.map(function (item) { return titleCase(item.item_type); }),
        types.map(function (item) { return item.count; })
      );
    }

    var statuses = readJSON('items-status-data', [], root);
    if (statuses.length) {
      doughnutChart(
        'itemsStatusChart',
        statuses.map(function (item) { return titleCase(item.status); }),
        statuses.map(function (item) { return item.count; }),
        { pie: true }
      );
    }

    var transactionTypes = readJSON('transaction-types-data', [], root);
    if (transactionTypes.length) {
      barChart('transactionTypesChart', transactionTypes.map(function (item) {
        return titleCase(item.transaction_type);
      }), [{
        label: 'Transactions',
        data: transactionTypes.map(function (item) { return number(item.count); }),
        color: palette().purple
      }], { integer: true });
    }

    var conditions = readJSON('items-condition-data', [], root);
    if (conditions.length) {
      doughnutChart(
        'itemsConditionChart',
        conditions.map(function (item) { return titleCase(item.condition); }),
        conditions.map(function (item) { return item.count; })
      );
    }
  }

  function initializeReportCharts(root) {
    if (!root || root.getAttribute('data-report-charts-ready') === 'true') return;
    var kind = root.getAttribute('data-report-kind');

    if (kind === 'dashboard') initializeDashboardCharts(root);
    if (kind === 'sales-force') initializeSalesCharts(root);
    if (kind === 'production') initializeProductionCharts(root);
    if (kind === 'social-leads') initializeSocialLeadCharts(root);
    if (kind === 'inventory') initializeInventoryCharts(root);

    root.setAttribute('data-report-charts-ready', 'true');
  }

  function setDateRangeError(form, message) {
    var errorBox = form.querySelector('[data-date-range-error]');
    if (!errorBox) return;
    errorBox.innerHTML = message
      ? '<svg aria-hidden="true" viewBox="0 0 24 24" width="14" height="14"><circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" stroke-width="2"></circle><line x1="12" y1="8" x2="12" y2="12" stroke="currentColor" stroke-width="2"></line><circle cx="12" cy="16" r="1" fill="currentColor"></circle></svg><span>' + message + '</span>'
      : '';
    errorBox.classList.toggle('is-visible', Boolean(message));
  }

  function localDateValue(date) {
    var year = date.getFullYear();
    var month = String(date.getMonth() + 1).padStart(2, '0');
    var day = String(date.getDate()).padStart(2, '0');
    return year + '-' + month + '-' + day;
  }

  function quickDateRange(days) {
    var end = new Date();
    end.setHours(0, 0, 0, 0);
    var start = new Date(end);
    start.setDate(start.getDate() - (days - 1));
    return { start: localDateValue(start), end: localDateValue(end) };
  }

  function bindDateRangeForms(root) {
    var scope = root || document;
    scope.querySelectorAll('[data-date-range-form]').forEach(function (form) {
      if (form.getAttribute('data-report-bound') === 'true') return;
      form.setAttribute('data-report-bound', 'true');

      var startInput = form.querySelector('[data-range-start]');
      var endInput = form.querySelector('[data-range-end]');
      var presetButtons = form.querySelectorAll('[data-date-range-preset]');
      if (!startInput || !endInput) return;

      function setActivePreset(activeButton) {
        presetButtons.forEach(function (button) {
          var isActive = button === activeButton;
          button.classList.toggle('active', isActive);
          button.setAttribute('aria-pressed', isActive ? 'true' : 'false');
        });
      }

      function clearActivePreset() {
        setActivePreset(null);
      }

      function detectActivePreset() {
        var matchingButton = null;
        presetButtons.forEach(function (button) {
          var days = parseInt(button.getAttribute('data-date-range-preset'), 10);
          if (!Number.isFinite(days) || days < 1) return;
          var range = quickDateRange(days);
          if (startInput.value === range.start && endInput.value === range.end) {
            matchingButton = button;
          }
        });
        setActivePreset(matchingButton);
      }

      function syncLimits(clearMessage) {
        endInput.min = startInput.value || '';
        if (startInput.value && endInput.value && endInput.value < startInput.value) {
          endInput.setCustomValidity('End Date cannot be earlier than Start Date.');
        } else {
          endInput.setCustomValidity('');
          if (clearMessage) setDateRangeError(form, '');
        }
      }

      function handleManualDateChange() {
        clearActivePreset();
        syncLimits(true);
      }

      startInput.addEventListener('change', handleManualDateChange);
      endInput.addEventListener('change', handleManualDateChange);
      startInput.addEventListener('input', handleManualDateChange);
      endInput.addEventListener('input', handleManualDateChange);

      presetButtons.forEach(function (button) {
        button.addEventListener('click', function () {
          var days = parseInt(button.getAttribute('data-date-range-preset'), 10);
          if (!Number.isFinite(days) || days < 1) return;

          var range = quickDateRange(days);
          startInput.value = range.start;
          endInput.value = range.end;
          setActivePreset(button);
          syncLimits(true);
          setDateRangeError(form, '');

          if (typeof form.requestSubmit === 'function') {
            form.requestSubmit();
          } else {
            var submitButton = form.querySelector('[type="submit"]');
            if (submitButton) submitButton.click();
            else form.submit();
          }
        });
      });

      form.addEventListener('submit', function (event) {
        syncLimits(false);
        if (!startInput.value || !endInput.value) {
          event.preventDefault();
          setDateRangeError(form, 'Select both a Start Date and an End Date.');
          (!startInput.value ? startInput : endInput).focus();
          return;
        }
        if (endInput.value < startInput.value) {
          event.preventDefault();
          setDateRangeError(form, 'End Date cannot be earlier than Start Date.');
          endInput.focus();
          return;
        }
        setDateRangeError(form, '');
      });

      syncLimits(false);
      detectActivePreset();
    });
  }

  function bindTableSearch(root) {
    var scope = root || document;
    scope.querySelectorAll('[data-report-search]').forEach(function (input) {
      if (input.getAttribute('data-report-bound') === 'true') return;
      input.setAttribute('data-report-bound', 'true');

      var table = scope.querySelector('#' + input.getAttribute('data-report-search')) ||
        document.getElementById(input.getAttribute('data-report-search'));
      if (!table) return;

      input.addEventListener('input', function () {
        var query = input.value.trim().toLowerCase();
        table.querySelectorAll('tbody tr').forEach(function (row) {
          row.hidden = Boolean(query) && row.textContent.toLowerCase().indexOf(query) === -1;
        });
      });
    });
  }

  function normalizePath(pathname) {
    return pathname.replace(/\/+$/, '') || '/';
  }

  function tabForPath(tabList, pathname) {
    var targetPath = normalizePath(pathname);
    return Array.prototype.find.call(tabList.querySelectorAll('[data-report-tab]'), function (tab) {
      return normalizePath(new URL(tab.href, window.location.href).pathname) === targetPath;
    }) || null;
  }

  function setActiveTab(tabList, pathname) {
    var activeTab = tabForPath(tabList, pathname);
    tabList.querySelectorAll('[data-report-tab]').forEach(function (tab) {
      var isActive = tab === activeTab;
      tab.classList.toggle('active', isActive);
      tab.classList.remove('is-loading-target');
      tab.setAttribute('aria-selected', isActive ? 'true' : 'false');
      tab.setAttribute('tabindex', isActive ? '0' : '-1');
    });
    return activeTab;
  }

  function setTabStatus(message) {
    var status = document.querySelector('[data-report-tab-status]');
    if (status) status.textContent = message || '';
  }

  function updateFilterDestination(url) {
    var form = document.querySelector('[data-date-range-form]');
    if (form) form.setAttribute('action', url.pathname);
    var reset = document.querySelector('[data-date-range-reset]');
    if (reset) reset.setAttribute('href', url.pathname);
  }

  function syncReportTopSection(parsedDocument, tabList) {
    var selector = '[data-report-top-section]';
    var incomingTopSection = parsedDocument.querySelector(selector);
    if (!incomingTopSection || !tabList) return;

    var reportsShell = tabList.closest('.reports-shell');
    var tabsWrapper = tabList.closest('.report-category-tabs-wrap');
    if (!reportsShell || !tabsWrapper) return;

    var currentTopSection = reportsShell.querySelector(selector);
    if (currentTopSection) currentTopSection.remove();

    var replacementTopSection = document.importNode(incomingTopSection, true);
    reportsShell.insertBefore(replacementTopSection, tabsWrapper);
  }

  function matchSocialLeadCardHeights(root) {
    var scope = root || document;
    var panel = scope.matches && scope.matches('[data-report-kind="social-leads"]')
      ? scope
      : scope.querySelector && scope.querySelector('[data-report-kind="social-leads"]');
    if (!panel) return;

    var reference = panel.querySelector('[data-social-size-reference]');
    var targets = panel.querySelectorAll('[data-social-size-target]');
    if (!reference || !targets.length) return;

    targets.forEach(function (card) {
      card.style.removeProperty('height');
      card.style.removeProperty('min-height');
      card.style.removeProperty('max-height');
    });

    var referenceHeight = Math.ceil(reference.getBoundingClientRect().height);
    if (!referenceHeight) return;

    targets.forEach(function (card) {
      var exactHeight = referenceHeight + 'px';
      card.style.setProperty('height', exactHeight, 'important');
      card.style.setProperty('min-height', exactHeight, 'important');
      card.style.setProperty('max-height', exactHeight, 'important');
    });

    resizeChartsWithin(panel);
  }

  var socialLeadSizeResizeTimer = null;
  function bindSocialLeadCardSizing() {
    if (window.__socialLeadReportSizeBound) return;
    window.__socialLeadReportSizeBound = true;
    window.addEventListener('resize', function () {
      window.clearTimeout(socialLeadSizeResizeTimer);
      socialLeadSizeResizeTimer = window.setTimeout(function () {
        matchSocialLeadCardHeights(document);
      }, 80);
    });
  }

  function matchInventoryCardHeights(root) {
    var scope = root || document;
    var panel = scope.matches && scope.matches('[data-report-kind="inventory"]')
      ? scope
      : scope.querySelector && scope.querySelector('[data-report-kind="inventory"]');
    if (!panel) return;

    var reference = panel.querySelector('[data-inventory-size-reference]');
    var targets = panel.querySelectorAll('[data-inventory-size-target]');
    if (!reference || !targets.length) return;

    // Clear previous inline dimensions before measuring the real reference card.
    targets.forEach(function (card) {
      card.style.removeProperty('height');
      card.style.removeProperty('min-height');
      card.style.removeProperty('max-height');
    });

    var referenceHeight = Math.ceil(reference.getBoundingClientRect().height);
    if (!referenceHeight) return;

    targets.forEach(function (card) {
      var exactHeight = referenceHeight + 'px';
      card.style.setProperty('height', exactHeight, 'important');
      card.style.setProperty('min-height', exactHeight, 'important');
      card.style.setProperty('max-height', exactHeight, 'important');
    });

    /* If the cards were resized after charts already existed (for example after
       a viewport change), synchronize Chart.js with the final card dimensions. */
    resizeChartsWithin(panel);
  }

  var inventorySizeResizeTimer = null;
  function bindInventoryCardSizing() {
    if (window.__inventoryReportSizeBound) return;
    window.__inventoryReportSizeBound = true;
    window.addEventListener('resize', function () {
      window.clearTimeout(inventorySizeResizeTimer);
      inventorySizeResizeTimer = window.setTimeout(function () {
        matchInventoryCardHeights(document);
      }, 80);
    });
  }

  function loadReportTab(url, options) {
    var settings = options || {};
    var tabList = document.querySelector('[data-report-tabs]');
    var currentPanel = document.getElementById('reportTabPanel');
    var targetUrl = new URL(url, window.location.href);
    var targetTab = tabList ? tabForPath(tabList, targetUrl.pathname) : null;

    if (!tabList || !currentPanel || !targetTab || typeof window.fetch !== 'function') {
      window.location.assign(targetUrl.href);
      return Promise.resolve();
    }

    if (tabRequestController) tabRequestController.abort();
    tabRequestController = typeof AbortController !== 'undefined' ? new AbortController() : null;
    var controller = tabRequestController;

    currentPanel.classList.add('is-loading');
    currentPanel.setAttribute('aria-busy', 'true');
    targetTab.classList.add('is-loading-target');
    setTabStatus('Loading ' + targetTab.querySelector('strong').textContent + '.');

    return window.fetch(targetUrl.href, {
      method: 'GET',
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
      signal: controller ? controller.signal : undefined
    })
      .then(function (response) {
        if (!response.ok) throw new Error('Report request failed with status ' + response.status);
        return response.text();
      })
      .then(function (html) {
        if (controller && controller !== tabRequestController) return;

        var parsed = new DOMParser().parseFromString(html, 'text/html');
        var incomingPanel = parsed.getElementById('reportTabPanel');
        if (!incomingPanel) throw new Error('The selected report did not return a tab panel.');

        syncReportTopSection(parsed, tabList);
        destroyChartsWithin(currentPanel);
        var replacement = document.importNode(incomingPanel, true);
        currentPanel.replaceWith(replacement);

        setActiveTab(tabList, targetUrl.pathname);
        updateFilterDestination(targetUrl);
        bindTableSearch(replacement);

        matchSocialLeadCardHeights(replacement);

        /* Inventory's equal-height cards must be resolved before Chart.js reads
           the Condition Profile canvas size. Initializing the chart first caused
           it to retain the pre-resize grid-row height until a full refresh. */
        matchInventoryCardHeights(replacement);
        initializeReportCharts(replacement);

        if (typeof window.feather !== 'undefined') window.feather.replace();
        if (settings.updateHistory !== false) {
          window.history.pushState({ reportTab: true }, '', targetUrl.href);
        }

        setTabStatus(targetTab.querySelector('strong').textContent + ' loaded.');
        window.setTimeout(function () { setTabStatus(''); }, 1200);
      })
      .catch(function (error) {
        if (error && error.name === 'AbortError') return;
        console.error('ReportsUI: tab loading failed.', error);
        window.location.assign(targetUrl.href);
      })
      .finally(function () {
        if (controller && controller !== tabRequestController) return;
        var panel = document.getElementById('reportTabPanel');
        if (panel) {
          panel.classList.remove('is-loading');
          panel.removeAttribute('aria-busy');
        }
        tabList.querySelectorAll('[data-report-tab]').forEach(function (tab) {
          tab.classList.remove('is-loading-target');
        });
      });
  }

  function bindReportTabs() {
    var tabList = document.querySelector('[data-report-tabs]');
    if (!tabList || tabList.getAttribute('data-report-bound') === 'true') return;
    tabList.setAttribute('data-report-bound', 'true');

    tabList.addEventListener('click', function (event) {
      var tab = event.target.closest('[data-report-tab]');
      if (!tab || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (tab.classList.contains('active')) return;
      loadReportTab(tab.href);
    });

    tabList.addEventListener('keydown', function (event) {
      var current = event.target.closest('[data-report-tab]');
      if (!current) return;
      var tabs = Array.prototype.slice.call(tabList.querySelectorAll('[data-report-tab]'));
      var index = tabs.indexOf(current);
      var nextIndex = null;

      if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length;
      if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length;
      if (event.key === 'Home') nextIndex = 0;
      if (event.key === 'End') nextIndex = tabs.length - 1;
      if (nextIndex === null) return;

      event.preventDefault();
      tabs[nextIndex].focus();
      tabs[nextIndex].click();
    });

    window.addEventListener('popstate', function () {
      var activeTab = tabForPath(tabList, window.location.pathname);
      if (activeTab) {
        loadReportTab(window.location.href, { updateHistory: false });
      } else {
        window.location.reload();
      }
    });
  }

  function init() {
    bindDateRangeForms(document);
    bindTableSearch(document);
    bindReportTabs();
    bindInventoryCardSizing();
    bindSocialLeadCardSizing();

    var tabList = document.querySelector('[data-report-tabs]');
    if (tabList) setActiveTab(tabList, window.location.pathname);

    /* Establish responsive card dimensions before charts are created so direct
       loads and AJAX tab navigation follow the same deterministic lifecycle. */
    matchInventoryCardHeights(document);
    matchSocialLeadCardHeights(document);
    document.querySelectorAll('[data-report-kind]').forEach(initializeReportCharts);

    if (typeof window.feather !== 'undefined') window.feather.replace();
  }

  window.ReportsUI = {
    init: init,
    readJSON: readJSON,
    number: number,
    titleCase: titleCase,
    formatDate: formatDate,
    formatNumber: formatNumber,
    formatMoney: formatMoney,
    palette: palette,
    rgba: rgba,
    lineChart: lineChart,
    barChart: barChart,
    doughnutChart: doughnutChart,
    initializeReportCharts: initializeReportCharts,
    matchInventoryCardHeights: matchInventoryCardHeights,
    matchSocialLeadCardHeights: matchSocialLeadCardHeights,
    renderSocialUserPerformanceChart: renderSocialUserPerformanceChart,
    resizeChartsWithin: resizeChartsWithin,
    loadReportTab: loadReportTab
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})(window, document);
