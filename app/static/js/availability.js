// availability.js: Real-time conflict checking and day timeline visualizer

document.addEventListener('DOMContentLoaded', () => {
    const resourceSelect = document.getElementById('checker-resource-select');
    const typeFilter = document.getElementById('checker-type-filter');
    const dateInput = document.getElementById('checker-date-input');
    const startTimeInput = document.getElementById('checker-start-time');
    const endTimeInput = document.getElementById('checker-end-time');
    const timelineTrack = document.getElementById('timeline-track');
    const candidateHighlight = document.getElementById('timeline-candidate-highlight');
    const resultBox = document.getElementById('availability-result-box');

    if (!resourceSelect || !dateInput || !startTimeInput || !endTimeInput) return;

    let debounceTimer = null;

    // Filter resources dropdown by type
    if (typeFilter) {
        typeFilter.addEventListener('change', () => {
            const selectedType = typeFilter.value;
            let firstVisible = null;
            Array.from(resourceSelect.options).forEach(opt => {
                const optType = opt.getAttribute('data-type');
                if (!selectedType || optType === selectedType) {
                    opt.style.display = 'block';
                    if (!firstVisible) firstVisible = opt;
                } else {
                    opt.style.display = 'none';
                }
            });
            if (firstVisible && resourceSelect.selectedOptions[0]?.style.display === 'none') {
                resourceSelect.value = firstVisible.value;
            }
            refreshTimelineBookings();
            triggerCheck();
        });
    }

    async function refreshTimelineBookings() {
        const resourceId = resourceSelect.value;
        const dateVal = dateInput.value;
        if (!resourceId || !dateVal || !timelineTrack) return;

        try {
            const resp = await fetch(`/availability/timeline-data?resource_id=${encodeURIComponent(resourceId)}&date=${encodeURIComponent(dateVal)}`);
            if (resp.ok) {
                const data = await resp.json();
                renderBookedSegments(data.segments || []);
            }
        } catch (err) {
            console.error('Error fetching timeline data:', err);
        }
    }

    function renderBookedSegments(segments) {
        // Remove existing booked blocks except markers and candidate highlight
        const existingBlocks = timelineTrack.querySelectorAll('.booked-segment-block');
        existingBlocks.forEach(b => b.remove());

        segments.forEach(seg => {
            const block = document.createElement('div');
            block.className = 'booked-segment-block absolute top-0 bottom-0 bg-rose-500/80 hover:bg-rose-600 text-white text-[10px] font-semibold flex items-center justify-center overflow-hidden transition rounded shadow-sm border border-rose-600 cursor-pointer';
            block.style.left = `${seg.left_pct}%`;
            block.style.width = `${seg.width_pct}%`;
            block.title = `${seg.event_name} (${seg.start_time} - ${seg.end_time})`;
            block.innerHTML = `<span class="truncate px-1">${seg.event_name}</span>`;
            timelineTrack.appendChild(block);
        });
    }

    function calculateTimePercentage(timeStr, dateStr) {
        if (!timeStr || !dateStr) return null;
        const fullDt = new Date(`${dateStr}T${timeStr}`);
        const dayStart = new Date(`${dateStr}T08:00`);
        const dayEnd = new Date(`${dateStr}T20:00`);

        const totalMinutes = (dayEnd - dayStart) / (1000 * 60);
        const offsetMinutes = (fullDt - dayStart) / (1000 * 60);

        let pct = (offsetMinutes / totalMinutes) * 100;
        return Math.max(0, Math.min(100, pct));
    }

    function updateCandidateHighlight(startPct, endPct, isAvailable) {
        if (!candidateHighlight) return;

        if (startPct === null || endPct === null || startPct >= endPct) {
            candidateHighlight.style.display = 'none';
            return;
        }

        candidateHighlight.style.display = 'block';
        candidateHighlight.style.left = `${startPct}%`;
        candidateHighlight.style.width = `${endPct - startPct}%`;

        if (isAvailable) {
            candidateHighlight.className = 'absolute top-0 bottom-0 z-20 border-2 border-emerald-500 bg-emerald-400/30 rounded flex items-center justify-center pointer-events-none transition-all';
        } else {
            candidateHighlight.className = 'absolute top-0 bottom-0 z-20 border-2 border-rose-500 bg-rose-500/30 rounded flex items-center justify-center pointer-events-none transition-all';
        }
    }

    async function performConflictCheck() {
        const resourceId = resourceSelect.value;
        const dateVal = dateInput.value;
        const startVal = startTimeInput.value;
        const endVal = endTimeInput.value;

        if (!resourceId || !dateVal || !startVal || !endVal) {
            if (resultBox) {
                resultBox.innerHTML = '<span class="text-slate-400 text-xs">Select a resource, date, and candidate time slot above.</span>';
            }
            if (candidateHighlight) candidateHighlight.style.display = 'none';
            return;
        }

        const startIso = `${dateVal}T${startVal}`;
        const endIso = `${dateVal}T${endVal}`;

        const startPct = calculateTimePercentage(startVal, dateVal);
        const endPct = calculateTimePercentage(endVal, dateVal);

        if (startVal >= endVal) {
            if (resultBox) {
                resultBox.innerHTML = `
                    <div class="p-3 bg-amber-50 border border-amber-300 rounded-lg text-xs font-semibold text-amber-800 flex items-center space-x-2">
                        <svg class="w-4 h-4 text-amber-600 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"></path></svg>
                        <span>Candidate end time must be strictly after start time.</span>
                    </div>`;
            }
            updateCandidateHighlight(startPct, endPct, false);
            return;
        }

        try {
            const resp = await fetch(`/availability/check?resource_id=${encodeURIComponent(resourceId)}&start=${encodeURIComponent(startIso)}&end=${encodeURIComponent(endIso)}`);
            if (resp.ok) {
                const data = await resp.json();
                updateCandidateHighlight(startPct, endPct, data.available);

                if (resultBox) {
                    if (data.available) {
                        resultBox.innerHTML = `
                            <div class="p-4 bg-emerald-50 border border-emerald-300 rounded-xl text-emerald-900 flex items-center justify-between">
                                <div class="flex items-center space-x-3">
                                    <span class="w-2.5 h-2.5 bg-emerald-500 rounded-full animate-pulse"></span>
                                    <div>
                                        <div class="text-sm font-bold">Time Window Available</div>
                                        <div class="text-xs text-emerald-700 mt-0.5">This resource is 100% free with no conflicting allocations for ${startVal} &ndash; ${endVal}.</div>
                                    </div>
                                </div>
                                <span class="px-2.5 py-1 bg-emerald-100 text-emerald-800 text-xs font-bold rounded-lg border border-emerald-200">Ready to Book</span>
                            </div>`;
                    } else {
                        const conflictInfo = data.conflicting_window ? ` (Conflicting with "${data.conflicting_window.event_name}" from ${data.conflicting_window.start.split('T')[1]} to ${data.conflicting_window.end.split('T')[1]})` : '';
                        resultBox.innerHTML = `
                            <div class="p-4 bg-rose-50 border border-rose-300 rounded-xl text-rose-900 flex items-center justify-between">
                                <div class="flex items-center space-x-3">
                                    <span class="w-2.5 h-2.5 bg-rose-500 rounded-full"></span>
                                    <div>
                                        <div class="text-sm font-bold">Schedule Conflict Detected</div>
                                        <div class="text-xs text-rose-700 mt-0.5">This resource is already booked during this time window${conflictInfo}.</div>
                                    </div>
                                </div>
                                <span class="px-2.5 py-1 bg-rose-100 text-rose-800 text-xs font-bold rounded-lg border border-rose-200">Unavailable</span>
                            </div>`;
                    }
                }
            }
        } catch (e) {
            console.error('Availability check failed:', e);
        }
    }

    function triggerCheck() {
        if (debounceTimer) clearTimeout(debounceTimer);
        debounceTimer = setTimeout(performConflictCheck, 350);
    }

    // Attach event listeners
    resourceSelect.addEventListener('change', () => {
        refreshTimelineBookings();
        triggerCheck();
    });

    dateInput.addEventListener('change', () => {
        refreshTimelineBookings();
        triggerCheck();
    });

    startTimeInput.addEventListener('input', triggerCheck);
    endTimeInput.addEventListener('input', triggerCheck);

    // Initial check
    triggerCheck();
});
