(function (window, document) {
  'use strict';

  function cssVar(name, fallback) {
    var value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return value || fallback;
  }

  function rgba(hex, alpha) {
    var clean = String(hex || '').replace('#', '').trim();
    if (clean.length === 3) clean = clean.split('').map(function (c) { return c + c; }).join('');
    if (!/^[0-9a-fA-F]{6}$/.test(clean)) return 'rgba(79, 142, 247, ' + alpha + ')';
    var number = parseInt(clean, 16);
    return 'rgba(' + ((number >> 16) & 255) + ', ' + ((number >> 8) & 255) + ', ' + (number & 255) + ', ' + alpha + ')';
  }

  function readJSON(id, fallback) {
    var node = document.getElementById(id);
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

  var compactNumber = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });
  var standardNumber = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
  var lkrNumber = new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'LKR',
    maximumFractionDigits: 0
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
    var colors = palette();
    var opts = options || {};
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
          legend: { display: normalized.length > 1, position: 'bottom', labels: { usePointStyle: true, boxWidth: 7, padding: 16 } },
          tooltip: {
            callbacks: opts.currency ? {
              label: function (context) { return context.dataset.label + ': ' + formatMoney(context.parsed.y); }
            } : undefined
          }
        },
        scales: commonScales(opts)
      }
    });
  }

  function barChart(id, labels, datasets, options) {
    if (!applyChartDefaults()) return null;
    var canvas = document.getElementById(id);
    if (!canvas) return null;
    var colors = palette();
    var opts = options || {};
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
    var scales = commonScales(opts);
    if (opts.horizontal) {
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
        indexAxis: opts.horizontal ? 'y' : 'x',
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: normalized.length > 1, position: 'bottom', labels: { usePointStyle: true, boxWidth: 7, padding: 16 } },
          tooltip: {
            callbacks: opts.currency ? {
              label: function (context) {
                var value = opts.horizontal ? context.parsed.x : context.parsed.y;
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
    var colors = palette();
    var opts = options || {};
    var chartColors = opts.colors || [colors.accent, colors.success, colors.warning, colors.purple, colors.danger, colors.accentHover, colors.dim];
    return new Chart(canvas, {
      type: opts.pie ? 'pie' : 'doughnut',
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
        cutout: opts.pie ? undefined : '62%',
        plugins: {
          legend: {
            position: 'bottom',
            labels: { usePointStyle: true, pointStyle: 'circle', boxWidth: 7, padding: 14 }
          }
        }
      }
    });
  }


  function setDateRangeError(form, message) {
    var errorBox = form.querySelector('[data-date-range-error]');
    if (!errorBox) return;
    errorBox.innerHTML = message
      ? '<svg aria-hidden="true" viewBox="0 0 24 24" width="14" height="14"><circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" stroke-width="2"></circle><line x1="12" y1="8" x2="12" y2="12" stroke="currentColor" stroke-width="2"></line><circle cx="12" cy="16" r="1" fill="currentColor"></circle></svg><span>' + message + '</span>'
      : '';
    errorBox.classList.toggle('is-visible', Boolean(message));
  }

  function bindDateRangeForms() {
    document.querySelectorAll('[data-date-range-form]').forEach(function (form) {
      var startInput = form.querySelector('[data-range-start]');
      var endInput = form.querySelector('[data-range-end]');
      if (!startInput || !endInput) return;

      function syncLimits(clearMessage) {
        endInput.min = startInput.value || '';
        if (startInput.value && endInput.value && endInput.value < startInput.value) {
          endInput.setCustomValidity('End Date cannot be earlier than Start Date.');
        } else {
          endInput.setCustomValidity('');
          if (clearMessage) setDateRangeError(form, '');
        }
      }

      startInput.addEventListener('change', function () { syncLimits(true); });
      endInput.addEventListener('change', function () { syncLimits(true); });
      startInput.addEventListener('input', function () { syncLimits(true); });
      endInput.addEventListener('input', function () { syncLimits(true); });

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
    });
  }

  function bindTableSearch() {
    document.querySelectorAll('[data-report-search]').forEach(function (input) {
      var table = document.getElementById(input.getAttribute('data-report-search'));
      if (!table) return;
      input.addEventListener('input', function () {
        var query = input.value.trim().toLowerCase();
        table.querySelectorAll('tbody tr').forEach(function (row) {
          row.hidden = query && row.textContent.toLowerCase().indexOf(query) === -1;
        });
      });
    });
  }

  function init() {
    bindDateRangeForms();
    bindTableSearch();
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
    doughnutChart: doughnutChart
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})(window, document);
