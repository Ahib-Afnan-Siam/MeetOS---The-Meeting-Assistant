// Central configuration for the frontend
// All environment variables should be accessed through this file

export const config = {
  // API configuration
  apiUrl: import.meta.env.VITE_API_URL || 'http://localhost:8000',
  
  // Add other environment variables here as needed
};