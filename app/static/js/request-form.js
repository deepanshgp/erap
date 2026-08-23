// request-form.js: Dynamic multi-resource form manager with alternative-resource swapping

document.addEventListener('DOMContentLoaded', () => {
    const container = document.getElementById('resource-rows-container');
    const addRowBtn = document.getElementById('add-resource-row-btn');

    if (!container || !addRowBtn) return;

    // Cache of active resources by type loaded into page or fetched via AJAX
    const localResourcesByType = window.ACTIVE_RESOURCES_BY_TYPE || {};

    async function fetchResourcesForType(type) {
        if (localResourcesByType[type]) {
            return localResourcesByType[type];
        }
        try {
            const resp = await fetch(`/resources/by-type/${encodeURIComponent(type)}`);
            if (resp.ok) {
                const data = await resp.json();
                localResourcesByType[type] = data.resources || [];
                return localResourcesByType[type];
            }
        } catch (e) {
            console.error('Error fetching resources for type:', type, e);
        }
        return [];
    }

    async function populateResourceSelect(typeSelect, resourceSelect, selectedResourceId = null) {
        const selectedType = typeSelect.value;
        resourceSelect.innerHTML = '<option value="">-- Loading resources... --</option>';

        if (!selectedType) {
            resourceSelect.innerHTML = '<option value="">-- First select resource type --</option>';
            return;
        }

        const resources = await fetchResourcesForType(selectedType);

        if (!resources || resources.length === 0) {
            resourceSelect.innerHTML = '<option value="">-- No active resources of this type --</option>';
            return;
        }

        let optionsHtml = '<option value="">-- Select a resource --</option>';
        resources.forEach(r => {
            const capText = r.capacity !== null && r.capacity !== undefined ? ` (Cap: ${r.capacity})` : '';
            const deptText = r.department ? ` [${r.department}]` : '';
            const isSel = selectedResourceId && String(r.id) === String(selectedResourceId) ? ' selected' : '';
            optionsHtml += `<option value="${r.id}"${isSel}>${r.name}${capText}${deptText}</option>`;
        });

        resourceSelect.innerHTML = optionsHtml;
    }

    function wireRow(row) {
        const typeSelect = row.querySelector('.resource-type-select');
        const resourceSelect = row.querySelector('.resource-select');
        const removeBtn = row.querySelector('.remove-row-btn');

        if (typeSelect && resourceSelect) {
            typeSelect.addEventListener('change', () => {
                populateResourceSelect(typeSelect, resourceSelect);
            });

            // If row has pre-selected type but empty resource select, populate it
            if (typeSelect.value && (!resourceSelect.options || resourceSelect.options.length <= 1)) {
                const initialResId = resourceSelect.getAttribute('data-initial-id');
                populateResourceSelect(typeSelect, resourceSelect, initialResId);
            }
        }

        if (removeBtn) {
            removeBtn.addEventListener('click', () => {
                const allRows = container.querySelectorAll('.resource-row');
                if (allRows.length > 1) {
                    row.remove();
                } else {
                    alert('At least one resource row is required.');
                }
            });
        }
    }

    // Initialize existing rows
    const existingRows = container.querySelectorAll('.resource-row');
    existingRows.forEach(wireRow);

    // Add new row button
    addRowBtn.addEventListener('click', () => {
        const template = document.getElementById('resource-row-template');
        if (!template) return;

        const clone = template.content.cloneNode(true);
        const newRow = clone.querySelector('.resource-row');
        container.appendChild(newRow);
        wireRow(newRow);

        // Populate initial options
        const typeSelect = newRow.querySelector('.resource-type-select');
        const resourceSelect = newRow.querySelector('.resource-select');
        if (typeSelect && resourceSelect && typeSelect.value) {
            populateResourceSelect(typeSelect, resourceSelect);
        }
    });

    // Wire up "Swap to Alternative" chips
    document.querySelectorAll('.swap-alternative-chip').forEach(chip => {
        chip.addEventListener('click', async (e) => {
            e.preventDefault();
            const targetRow = chip.closest('.resource-row');
            const targetResId = chip.getAttribute('data-resource-id');
            const targetType = chip.getAttribute('data-resource-type');

            if (!targetRow || !targetResId) return;

            const typeSelect = targetRow.querySelector('.resource-type-select');
            const resourceSelect = targetRow.querySelector('.resource-select');

            if (typeSelect && targetType) {
                typeSelect.value = targetType;
                // If direct value assignment didn't match (e.g. casing), search case-insensitively
                if (!typeSelect.value) {
                    for (let opt of typeSelect.options) {
                        if (opt.value.toLowerCase() === targetType.toLowerCase()) {
                            typeSelect.value = opt.value;
                            break;
                        }
                    }
                }
            }

            if (typeSelect && resourceSelect) {
                await populateResourceSelect(typeSelect, resourceSelect, targetResId);
                resourceSelect.value = String(targetResId);
                resourceSelect.dispatchEvent(new Event('change', { bubbles: true }));
            }

            // Remove failed highlight and error feedback on this row
            targetRow.classList.remove('border-rose-300', 'bg-rose-50/40', 'ring-1', 'ring-rose-200');
            targetRow.classList.add('border-emerald-300', 'bg-emerald-50/20');
            const feedback = targetRow.querySelector('.row-failure-feedback');
            if (feedback) {
                feedback.innerHTML = `<span class="text-xs text-emerald-700 font-semibold">Swapped to alternative. Ready to review and resubmit.</span>`;
            }
        });
    });
});
