import type { Metadata } from 'next';
import './globals.css';
import { ThemeProvider } from '@/components/ThemeProvider';
import AppShell from '@/components/AppShell';

export const metadata: Metadata = {
  title: 'Havenly — BC Neighbourhood Intelligence',
  description: 'Enter a BC postal code and get a persona-weighted livability score across 10 categories.',
  openGraph: {
    title: 'Havenly — BC Neighbourhood Intelligence',
    description: 'Discover the best BC neighbourhoods for your lifestyle.',
    siteName: 'Havenly',
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <ThemeProvider>
          <AppShell>
            {children}
          </AppShell>
        </ThemeProvider>
      </body>
    </html>
  );
}
