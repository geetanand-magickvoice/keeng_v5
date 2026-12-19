/** Shared master-category icons for service pickers. */
import {
  Droplets, Gift, Hand, Layers, Palette, Scissors, Smile, Sparkles, User, Wind,
} from 'lucide-react'

export const CATEGORY_ICONS = {
  scissors: Scissors,
  droplets: Droplets,
  sparkles: Sparkles,
  palette: Palette,
  wind: Wind,
  user: User,
  smile: Smile,
  hand: Hand,
  thread: Scissors,
  lipstick: Sparkles,
  layers: Layers,
  gift: Gift,
}

export function categoryIcon(key) {
  return CATEGORY_ICONS[key] || Sparkles
}

/** Names of the demo catalogue. Matches backend SAMPLE_CATALOGUE. */
export const DEMO_CATEGORY_NAMES = [
  'Haircuts & Styling',
  'Hair Wash & Conditioning',
  'Hair Spa & Treatments',
  'Hair Coloring',
  'Hair Straightening & Perming',
  'Beard & Moustache',
  'Facial & Skin Care',
  'Manicure & Pedicure',
  'Threading & Waxing',
  'Makeup & Party Makeup',
  'Hair Extensions',
  'Special Packages',
]

/** Short label for category tiles when the full name is long. */
export function categoryShortName(name = '') {
  const map = {
    'Haircuts & Styling': 'Haircuts',
    'Hair Wash & Conditioning': 'Hair Wash',
    'Hair Spa & Treatments': 'Hair Spa',
    'Hair Coloring': 'Colour',
    'Hair Straightening & Perming': 'Straighten',
    'Beard & Moustache': 'Beard',
    'Facial & Skin Care': 'Facial',
    'Manicure & Pedicure': 'Nails',
    'Threading & Waxing': 'Waxing',
    'Makeup & Party Makeup': 'Makeup',
    'Hair Extensions': 'Extensions',
    'Special Packages': 'Packages',
  }
  return map[name] || name
}
