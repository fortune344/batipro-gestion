/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./gestion/**/*.py",
  ],
  theme: {
    extend: {
      fontFamily: {
        display: ['"Bricolage Grotesque"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        sans: ['"Plus Jakarta Sans"', 'ui-sans-serif', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        canvas: '#F3ECE1',
        sand: {
          DEFAULT: '#F3ECE1',
          deep: '#E5D9C7',
          tint: '#F6F0E6',
        },
        surface: {
          DEFAULT: '#FAF6EF',
          muted: '#EFE7DA',
          subtle: '#F6F0E6',
        },
        line: {
          DEFAULT: '#DDD0BC',
          strong: '#C9B99F',
        },
        ink: {
          DEFAULT: '#1D1916',
          secondary: '#4C453E',
          muted: '#6B6258',
        },
        indigo: {
          DEFAULT: '#16233E',
          dark: '#0F182D',
          hover: '#1E2F52',
          active: '#253961',
          border: '#243454',
          soft: '#EBF0F7',
        },
        sidebar: {
          DEFAULT: '#16233E',
          hover: '#1E2F52',
          active: '#253961',
          border: '#243454',
        },
        ochre: {
          DEFAULT: '#C88A2E',
          soft: '#FBF2E3',
        },
        savannah: {
          DEFAULT: '#1B6B49',
          soft: '#E9F5EE',
        },
        accent: {
          DEFAULT: '#A63E20',
          hover: '#8E3319',
          active: '#752913',
          soft: '#F6E5DE',
          border: '#E9C5B6',
          text: '#8E3319',
        },
        brand: {
          50: '#F6E5DE',
          100: '#EED2C6',
          200: '#E9C5B6',
          500: '#B84A2A',
          600: '#A63E20',
          700: '#8E3319',
          800: '#752913',
          900: '#5C1E0D',
        },
      },
      boxShadow: {
        card: '0 1px 2px rgba(22, 35, 62, 0.05)',
        elevated: '0 10px 28px -6px rgba(22, 35, 62, 0.14), 0 2px 6px -2px rgba(22, 35, 62, 0.06)',
      },
    },
  },
  plugins: [],
};
