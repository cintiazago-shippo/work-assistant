"""Present mode's data (F8 IMP-FR-20, IMP-FR-22, M3.5-D24 to D27, S3.5.5): the deck, my name on
the slides with its suggestion, and each period's "What's next"."""

from dataclasses import dataclass

from work_assistant.modules.impact.application.deck import Deck, build_deck
from work_assistant.modules.impact.application.page import ReportHandler
from work_assistant.modules.impact.application.ports import DeckWriter, NameSuggestions
from work_assistant.modules.impact.application.report import Period, SummaryHandler, UowFactory
from work_assistant.modules.impact.domain.presenting import clean_name, clean_whats_next


@dataclass(frozen=True)
class PresenterSettings:
    #: What I set in Settings → Impact; None uses the suggestion.
    name: str | None
    #: My Jira name, else my GitHub name; None when neither can be read.
    suggestion: str | None

    @property
    def shown(self) -> str | None:
        return self.name or self.suggestion


class GetSettingsHandler:
    def __init__(self, *, uow: UowFactory, names: NameSuggestions) -> None:
        self._uow = uow
        self._names = names

    async def __call__(self) -> PresenterSettings:
        async with self._uow() as uow:
            name = await uow.presenting.name()
        return PresenterSettings(name=name, suggestion=await self._names.suggest())


class SetSettingsHandler:
    def __init__(self, *, uow: UowFactory, names: NameSuggestions) -> None:
        self._uow = uow
        self._names = names

    async def __call__(self, name: str | None) -> PresenterSettings:
        cleaned = clean_name(name)
        async with self._uow() as uow:
            await uow.presenting.set_name(cleaned)
            await uow.commit()
        return PresenterSettings(name=cleaned, suggestion=await self._names.suggest())


class GetWhatsNextHandler:
    def __init__(self, *, uow: UowFactory) -> None:
        self._uow = uow

    async def __call__(self, period: Period) -> str | None:
        async with self._uow() as uow:
            return await uow.presenting.whats_next(period.first, period.last)


class SetWhatsNextHandler:
    """Saved per period (M3.5-D26); empty removes it."""

    def __init__(self, *, uow: UowFactory) -> None:
        self._uow = uow

    async def __call__(self, period: Period, text: str | None) -> str | None:
        cleaned = clean_whats_next(text)
        async with self._uow() as uow:
            await uow.presenting.set_whats_next(period.first, period.last, cleaned)
            await uow.commit()
        return cleaned


class DeckHandler:
    """``GET /impact/deck``: the slides, shared by present mode and the export."""

    def __init__(
        self,
        *,
        uow: UowFactory,
        summary: SummaryHandler,
        report: ReportHandler,
        settings: GetSettingsHandler,
    ) -> None:
        self._uow = uow
        self._summary = summary
        self._report = report
        self._settings = settings

    async def __call__(
        self, period: Period, *, compare: bool = True, previous: Period | None = None
    ) -> Deck:
        summary = await self._summary(period, compare=compare, previous=previous)
        page = await self._report(period, compare=compare, previous=previous)
        async with self._uow() as uow:
            whats_next = await uow.presenting.whats_next(period.first, period.last)
        presenter = await self._settings()
        return build_deck(
            first=period.first,
            last=period.last,
            summary=summary,
            page=page,
            name=presenter.shown,
            whats_next=whats_next,
        )


@dataclass(frozen=True)
class DeckFile:
    name: str
    content: bytes


class ExportDeckHandler:
    """``GET /impact/deck.pptx``: the same deck as present mode, as a PowerPoint file
    (IMP-FR-21); its name is "<title>.pptx", e.g. "Impact November 2026.pptx"."""

    def __init__(self, *, deck: DeckHandler, writer: DeckWriter) -> None:
        self._deck = deck
        self._writer = writer

    async def __call__(
        self, period: Period, *, compare: bool = True, previous: Period | None = None
    ) -> DeckFile:
        built = await self._deck(period, compare=compare, previous=previous)
        name = built.title.replace(" · ", " ").replace("\u2013", "-").replace(",", "")
        return DeckFile(name=f"{name}.pptx", content=self._writer.write(built))
