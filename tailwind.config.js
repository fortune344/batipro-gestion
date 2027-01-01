/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./gestion/**/*.py",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter"', 'ui-sans-serif', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        canvas: '#F8F7F4',
        surface: {
          DEFAULT: '#FFFFFF',
          muted: '#F3F1EC',
          subtle: '#FAF9F6',
        },
        line: {
          DEFAULT: '#E7E5E0',
          strong: '#D6D3CC',
        },
        ink: {
          DEFAULT: '#181715',
          secondary: '#57534E',
          muted: '#78716C',
        },
        sidebar: {
          DEFAULT: '#161513',
          hover: '#22201D',
          active: '#292622',
          border: '#2A2724',
        },
        accent: {
          DEFAULT: '#B84A24',
          hover: '#9E3C1B',
          active: '#853115',
          soft: '#FDF3EE',
          border: '#F3D3C3',
          text: '#9E3C1B',
        },
        // Keep brand alias mapped to accent so untouched phase-2 pages look cohesive immediately
        brand: {
          50: '#FDF3EE',
          100: '#FAE3D7',
          200: '#F3D3C3',
          500: '#C2572A',
          600: '#B84A24',
          700: '#9E3C1B',
          800: '#853115',
          900: '#6B2610',
        },
      },
      boxShadow: {
        card: '0 1px 2px rgba(24, 23, 21, 0.04)',
        elevated: '0 8px 24px -4px rgba(24, 23, 21, 0.08), 0 2px 6px -2px rgba(24, 23, 21, 0.04)',
      },
    },
  },
  plugins: [],
};
