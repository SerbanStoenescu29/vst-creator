#pragma once

#include <JuceHeader.h>
#include "PluginProcessor.h"

class SimpleDelayAudioProcessorEditor final : public juce::AudioProcessorEditor
{
public:
    explicit SimpleDelayAudioProcessorEditor(SimpleDelayAudioProcessor&);
    ~SimpleDelayAudioProcessorEditor() override = default;

    void paint(juce::Graphics&) override;
    void resized() override;

private:
    SimpleDelayAudioProcessor& processor;

    juce::Slider delayTimeSlider;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> delayTimeAttachment;
    juce::Label delayTimeLabel;
    juce::Label title;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(SimpleDelayAudioProcessorEditor)
};
