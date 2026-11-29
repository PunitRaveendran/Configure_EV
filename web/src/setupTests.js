import '@testing-library/jest-dom'

if (typeof window !== 'undefined' && typeof window.URL.createObjectURL === 'undefined') {
  window.URL.createObjectURL = () => 'blob:mock'
}
