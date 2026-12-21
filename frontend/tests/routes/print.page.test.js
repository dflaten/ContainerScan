import { fireEvent, render, screen } from '@testing-library/svelte';
import { describe, expect, test, vi } from 'vitest';

import Page from '../../src/routes/print/+page.svelte';

function buildContainer(overrides = {}) {
  return {
    id: 'container-1',
    code: 'AA-11',
    name: 'Garage Box 3',
    room_id: 'room-1',
    label_id: 'label-1',
    ...overrides
  };
}

function buildData(overrides = {}) {
  return {
    autoPrint: false,
    missingEmptyLabelsNotice: false,
    printError: null,
    qrImageUrls: { 'container-1': 'data:image/png;base64,abc123' },
    selectedContainers: [buildContainer()],
    ...overrides
  };
}

describe('print route', () => {
  test('renders a printable tile for each selected container', () => {
    render(Page, { data: buildData() });

    expect(
      screen.getByRole('heading', { name: /1 new label ready for one sheet/i })
    ).toBeInTheDocument();
    expect(screen.getByAltText(/qr label for aa-11/i)).toHaveAttribute(
      'src',
      'data:image/png;base64,abc123'
    );
  });

  test('renders the new full-sheet action before a preview exists', () => {
    render(Page, {
      data: buildData({
        qrImageUrls: {},
        selectedContainers: []
      })
    });

    expect(screen.getByRole('button', { name: /preview new full sheet/i })).toBeInTheDocument();
  });

  test('hides the preview intro once a preview is shown', () => {
    render(Page, { data: buildData() });

    expect(screen.queryByRole('button', { name: /preview new full sheet/i })).not.toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: /1 new label ready for one sheet/i })
    ).toBeInTheDocument();
  });

  test('saves and prints from a draft, with a cancel link back to the print page', () => {
    render(Page, {
      data: buildData({
        draftSheet: {
          containers: [buildContainer()]
        }
      })
    });

    expect(screen.queryByRole('button', { name: /create full sheet/i })).not.toBeInTheDocument();

    const printButton = screen.getByRole('button', { name: /print this sheet/i });
    const cancelLink = screen.getByRole('link', { name: /cancel/i });
    const printableSheet = screen.getByLabelText(/printable label sheet/i);

    expect(printButton.closest('form')).toHaveAttribute('action', '?/createFullSheet');
    expect(printButton.closest('form')).toContainElement(
      document.querySelector('input[name="draft_code"][value="AA-11"]')
    );
    expect(cancelLink).toHaveAttribute('href', '/print');

    expect(
      printButton.compareDocumentPosition(printableSheet) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(
      cancelLink.compareDocumentPosition(printableSheet) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  test('prints automatically after a draft is saved for printing', async () => {
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});
    const completeSpy = vi
      .spyOn(window.HTMLImageElement.prototype, 'complete', 'get')
      .mockReturnValue(true);

    render(Page, {
      data: buildData({
        autoPrint: true
      })
    });

    await vi.waitFor(() => expect(printSpy).toHaveBeenCalled());
    completeSpy.mockRestore();
    printSpy.mockRestore();
  });

  test('does not show the new sheet panel until a preview has been generated', () => {
    render(Page, {
      data: buildData({
        qrImageUrls: {},
        selectedContainers: []
      })
    });

    expect(screen.queryByText('New Sheet', { exact: true })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/printable label sheet/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/no draft sheet yet/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /preview new full sheet/i })).toBeInTheDocument();
  });

  test('shows a notice when redirected because no empty labels are available', () => {
    render(Page, {
      data: buildData({
        missingEmptyLabelsNotice: true,
        selectedContainers: []
      })
    });

    expect(
      screen.getByText(/no empty labels are currently available\./i)
    ).toBeInTheDocument();
  });

  test('calls window.print from the toolbar action', async () => {
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    render(Page, { data: buildData() });
    await fireEvent.click(screen.getByRole('button', { name: /print this sheet/i }));

    expect(printSpy).toHaveBeenCalled();
  });
});
