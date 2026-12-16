import navStarsea from './icons/nav-starsea.webp';
import navPlan from './icons/nav-plan.webp';
import navCards from './icons/nav-cards.webp';
import footprintIcon from './icons/footprint.png';
import fishIcon from './icons/fish-2.webp';
import homeWorld from './icons/home-world.webp';

/** Bundled offline game sprites matching the Artideck Chapter 8 iconography. */
export const GAME_ICONS = {
  footprint: footprintIcon,
  starsea: navStarsea,
  plan: navPlan,
  cards: navCards,
  fish: fishIcon,
  homeWorld,
} as const;
