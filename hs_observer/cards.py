"""Explicitly labelled visual references; never infer IDs from base stats."""
import json
from .capture import read_image, crop_region
from .observer import strict_match, ROOT


class CardReferences:
    def __init__(self, entries):
        catalog=json.loads((ROOT/'crates/taverngym/data/cards.json').read_text(encoding='utf-8'))
        self.catalog={card['id']:card for card in catalog['cards']}
        self.templates=[]
        for entry in entries:
            card_id=entry['card_id']
            if card_id not in self.catalog:
                raise ValueError(f'Identyfikator nie istnieje w katalogu: {card_id}')
            if entry.get('verified') is not True:
                raise ValueError('Wzorzec karty wymaga jawnej weryfikacji etykiety')
            image=read_image(ROOT/entry['image'])
            if 'rect' in entry: image=crop_region(image,entry['rect'])
            self.templates.append((card_id,image))

    def identify(self, image):
        reading=strict_match(image,self.templates)
        card=self.catalog.get(reading['value'])
        return dict(card_id=reading['value'],name=card['name'] if card else None,
                    kind=card['kind'] if card else None,match=reading)
