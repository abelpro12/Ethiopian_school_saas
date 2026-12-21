/** Tailwind build for the main app stylesheet (static/css/tailwind.min.css).
 *  Rebuild with `npm run build:css` after adding classes; CI fails if the committed file is stale.
 *  Pages that load the in-browser Tailwind script (public Seattle pages, exam room, video guest
 *  room) configure themselves and are not affected by this file. */
const colors = require('tailwindcss/colors');

module.exports = {
  content: [
    './templates/**/*.html',
    './apps/**/*.{py,html}',
    './core/**/*.py',
    './static/js/**/*.js',
  ],
  // Classes built from template variables, e.g. bg-{{ card.color }}-50 on the supervision dashboard.
  safelist: [
    { pattern: /^(bg|border|text)-(emerald|indigo|purple|blue|amber|rose|teal|cyan)-(50|100|600)$/ },
  ],
  theme: {
    extend: {
      spacing: { 4.5: '1.125rem', 13: '3.25rem' },
      colors: {
        brand: colors.indigo,
        saBlue: {
          50: '#eff6ff', 100: '#dbeafe', 200: '#bfdbfe', 300: '#93c5fd', 400: '#60a5fa',
          500: '#3b82f6', 600: '#2563eb', 700: '#1d4ed8', 800: '#1e40af', 900: '#1e3a8a', 950: '#0b1329',
        },
      },
      fontFamily: {
        sans: ['Inter', 'sans-serif'],
        heading: ['Outfit', 'sans-serif'],
        amharic: ['"Noto Sans Ethiopic"', 'Nyala', 'Inter', 'sans-serif'],
      },
      // Tailwind 4 names that templates already use.
      boxShadow: {
        '2xs': '0 1px rgb(0 0 0 / 0.05)',
        xs: '0 1px 2px 0 rgb(0 0 0 / 0.05)',
      },
      backdropBlur: { xs: '2px' },
      keyframes: {
        'fade-in': { from: { opacity: '0' }, to: { opacity: '1' } },
        'scale-in': { from: { opacity: '0', transform: 'scale(.96)' }, to: { opacity: '1', transform: 'scale(1)' } },
      },
      animation: {
        'fade-in': 'fade-in .2s ease-out both',
        'scale-in': 'scale-in .2s ease-out both',
        'scale-up': 'scale-in .2s ease-out both',
      },
    },
  },
  plugins: [],
};
